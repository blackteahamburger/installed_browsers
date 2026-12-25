import ntpath
import os
import platform
import re
import sys
from collections.abc import Iterator
from itertools import count
from pathlib import PureWindowsPath
from typing import Any

from .common import NO_DEFAULT_BROWSER, OS, Browser

if sys.platform == "win32":
    import winreg

    import win32api
    from pywintypes import error as Win32Error
else:
    # The registry and version API are supplied by test doubles on other platforms.
    winreg: Any = None
    win32api: Any = None
    Win32Error = OSError


# dictionary of possible browsers
POSSIBLE_BROWSERS = {
    "Google Chrome": "chrome",
    "Google Chrome Canary": "chrome-canary",
    "Chromium": "chromium",
    "Mozilla Firefox": "firefox",
    "Firefox Developer Edition": "firefox-developer",
    "Firefox Nightly": "firefox-nightly",
    "Opera Stable": "opera-stable",
    "Opera beta": "opera-beta",
    "Opera developer": "opera-developer",
    "Microsoft Edge": "msedge",
    "Microsoft Edge Beta": "msedge-beta",
    "Microsoft Edge Dev": "msedge-dev",
    "Microsoft Edge Canary": "msedge-canary",
    "Internet Explorer": "msie",
    "Brave": "brave",
    "Brave Beta": "brave-beta",
    "Brave Nightly": "brave-nightly",
    "Vivaldi": "vivaldi",
    "Min": "min",
    "Pale Moon": "pale-moon",
    "Shift Browser": "shift",
    "DuckDuckGo": "duckduckgo",
}

# dictionary of default browsers
DEFAULT_BROWSER_DETAILS = {
    "ChromeHTML": "Google Chrome",
    "ChromeSSHTM": "Google Chrome Canary",
    "ChromiumHTM": "Chromium",
    "OperaStable": "Opera Stable",
    "Operabeta": "Opera beta",
    "Operadeveloper": "Opera developer",
    "MSEdgeHTM": "Microsoft Edge",
    "MSEdgeBHTML": "Microsoft Edge Beta",
    "MSEdgeDHTML": "Microsoft Edge Dev",
    "MSEdgeSSHTM": "Microsoft Edge Canary",
    "IE.HTTP": "Internet Explorer",
    "BraveHTML": "Brave",
    "BraveBHTML": "Brave Beta",
    "BraveSSHTM": "Brave Nightly",
    "VivaldiHTM": "Vivaldi",
    "Min": "Min",
    "PaleMoonURL": "Pale Moon",
    "ShiftHTM": "Shift Browser",
    "duckduckgo": "DuckDuckGo",
}

POSSIBLE_BROWSER_NAMES = {name: description for description, name in POSSIBLE_BROWSERS.items()}

_CLIENTS = r"Software\Clients\StartMenuInternet"
_CLASSES = r"Software\Classes"
_USER_CHOICE = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
_OPEN_COMMAND = r"shell\open\command"
_FIREFOX_CHANNELS = ("Mozilla Firefox", "Firefox Developer Edition", "Firefox Nightly")
# Some clients register unquoted paths with spaces. Stop before arguments or an icon index.
_EXECUTABLE = re.compile(r'^\s*(?:"([^"]+\.exe)"|([^"]+?\.exe))(?=$|\s|,)', re.IGNORECASE)


def _string(key: Any, name: str = "") -> str | None:
    # QueryValue rejects REG_EXPAND_SZ, even for a key's default value.
    try:
        value, kind = winreg.QueryValueEx(key, name)
    except OSError:
        return None
    if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and isinstance(value, str) and value:
        return value
    return None


def _default_value(key: Any, subkey: str) -> str | None:
    try:
        with winreg.OpenKey(key, subkey) as child:
            return _string(child)
    except OSError:
        return None


def _executable(command: str | None) -> str | None:
    if not isinstance(command, str) or not command:
        return None
    # Some applications also use %VAR% in plain REG_SZ commands.
    try:
        match = _EXECUTABLE.match(winreg.ExpandEnvironmentStrings(command))
    except (OSError, ValueError):
        return None
    if not match:
        return None
    path = match[1] or match[2]
    return path if os.path.isfile(path) else None


def _create_browser_version(path: str) -> str:
    try:
        info = win32api.GetFileVersionInfo(path, "\\")
        ms = info["FileVersionMS"]
        ls = info["FileVersionLS"]
        return ".".join(map(str, (win32api.HIWORD(ms), win32api.LOWORD(ms), win32api.HIWORD(ls), win32api.LOWORD(ls))))
    except (OSError, Win32Error, KeyError, TypeError, ValueError):
        # A valid executable does not necessarily include a version resource.
        return ""


def _subkeys(tree: int, path: str, access: int) -> Iterator[tuple[Any, str]]:
    try:
        with winreg.OpenKey(tree, path, access=access) as key:
            for index in count():
                yield key, winreg.EnumKey(key, index)
    except OSError:
        # Missing hive, inaccessible key, or end of enumeration.
        return


def _has_web_associations(key: Any, subkey: str) -> bool:
    # Legacy clients can register without Capabilities. Some file handlers
    # register here too, but advertise only unrelated formats such as PDF.
    try:
        with winreg.OpenKey(key, rf"{subkey}\Capabilities") as caps:
            for group, names in (("URLAssociations", ("http", "https")), ("FileAssociations", (".htm", ".html"))):
                try:
                    with winreg.OpenKey(caps, group) as associations:
                        if any(_string(associations, name) for name in names):
                            return True
                except OSError:
                    continue
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return False


def _registered_clients(tree: int, access: int, include_unknown: bool) -> Iterator[tuple[str, str]]:
    for key, subkey in _subkeys(tree, _CLIENTS, access):
        description = _default_value(key, subkey) or subkey
        if description not in POSSIBLE_BROWSERS:
            if not include_unknown or not _has_web_associations(key, subkey):
                continue
        path = _executable(_default_value(key, rf"{subkey}\{_OPEN_COMMAND}"))
        if path:
            yield description, path


def _appx_browser(key: Any, app_id: str, *, default: bool = False) -> tuple[str, str] | None:
    try:
        with winreg.OpenKey(key, rf"{app_id}\Application") as app:
            model = _string(app, "AppUserModelID")
            description = _string(app, "ApplicationName")
    except OSError:
        return None
    if not model or not description:
        return None
    if description != "DuckDuckGo" or "DesktopBrowser" not in model:
        if not default:
            return None
        description = "unknown"
    path = _executable(_default_value(key, rf"{app_id}\{_OPEN_COMMAND}"))
    return (description, path) if path else None


def _registrations(include_unknown: bool, include_appx: bool) -> Iterator[tuple[str, str]]:
    yield from _registered_clients(winreg.HKEY_CURRENT_USER, winreg.KEY_READ, include_unknown)
    view = winreg.KEY_WOW64_32KEY if platform.architecture()[0] == OS.WIN32 else winreg.KEY_WOW64_64KEY
    yield from _registered_clients(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_READ | view, include_unknown)
    if include_appx:
        for key, subkey in _subkeys(winreg.HKEY_CURRENT_USER, _CLASSES, winreg.KEY_READ):
            if subkey.startswith("AppX"):
                app = _appx_browser(key, subkey)
                if app:
                    yield app


def _identity(path: str) -> str:
    return ntpath.normcase(ntpath.normpath(path))


def _installations(*, include_unknown: bool = False, include_appx: bool = False) -> Iterator[tuple[str, str]]:
    """Prefer the first known registration per executable, then the first unknown one."""
    by_path: dict[str, tuple[str, str]] = {}
    for description, path in _registrations(include_unknown, include_appx):
        identity = _identity(path)
        if identity in by_path:
            if by_path[identity][0] in POSSIBLE_BROWSERS or description not in POSSIBLE_BROWSERS:
                continue
            # Keep the order of the winning registrations for first-match queries.
            del by_path[identity]
        by_path[identity] = description, path
        if not include_unknown:
            # A known result cannot be superseded. Single queries can stop here.
            yield description, path
    if include_unknown:
        yield from by_path.values()


def _find(name: str) -> tuple[str, str] | None:
    if not isinstance(name, str) or name not in POSSIBLE_BROWSER_NAMES:
        return None
    wanted = POSSIBLE_BROWSER_NAMES[name]
    return next((item for item in _installations(include_appx=name == "duckduckgo") if item[0] == wanted), None)


def _details(description: str, path: str) -> Browser:
    return Browser(
        name=POSSIBLE_BROWSERS.get(description, "unknown"),
        description=description,
        version=_create_browser_version(path),
        location=path,
    )


def browsers() -> Iterator[Browser]:
    """Yield each distinct installation once, preferring recognized browser names."""
    for description, path in _installations(include_unknown=True, include_appx=True):
        yield _details(description, path)


def do_i_have_installed(name: str) -> bool:
    return _find(name) is not None


def get_details_of(name: str) -> Browser | None:
    installation = _find(name)
    return _details(*installation) if installation else None


def _firefox_channel(path: str) -> str:
    identity = _identity(path)
    for description, client in _installations():
        if description in _FIREFOX_CHANNELS and _identity(client) == identity:
            return description

    # Older registrations may only supply a path with a channel-specific directory.
    for part in reversed(PureWindowsPath(path).parent.parts):
        for channel in _FIREFOX_CHANNELS:
            if part.casefold() == channel.casefold():
                return channel
    return "Mozilla Firefox"


def _default_firefox(prog_id: str) -> str:
    # The icon may be a separate .ico or belong to another installation.
    for subkey in (_OPEN_COMMAND, "DefaultIcon"):
        for tree in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            value = _default_value(tree, rf"{_CLASSES}\{prog_id}\{subkey}")
            if not value:
                continue
            path = _executable(value)
            if path:
                return _firefox_channel(path)
            if subkey == _OPEN_COMMAND:
                return NO_DEFAULT_BROWSER
    return NO_DEFAULT_BROWSER


def what_is_the_default_browser() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _USER_CHOICE) as key:
            prog_id = _string(key, "ProgId")
        if not prog_id:
            return NO_DEFAULT_BROWSER
        if prog_id.startswith(("FirefoxURL-", "FirefoxHTML-")):
            return _default_firefox(prog_id)
        if prog_id.startswith("AppX"):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CLASSES) as classes:
                app = _appx_browser(classes, prog_id, default=True)
                return app[0] if app else NO_DEFAULT_BROWSER
    except OSError:
        return NO_DEFAULT_BROWSER

    # IE.HTTP is a complete ProgId, while Chromium-based browsers may append a profile suffix.
    description = DEFAULT_BROWSER_DETAILS.get(prog_id) or DEFAULT_BROWSER_DETAILS.get(prog_id.partition(".")[0])
    if description is None:
        return "unknown"
    return description if do_i_have_installed(POSSIBLE_BROWSERS[description]) else NO_DEFAULT_BROWSER
