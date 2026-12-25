import ntpath
import os
import platform
import re
import sys
from collections.abc import Iterator
from itertools import count
from typing import Any

from .common import NO_DEFAULT_BROWSER, Browser, OS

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
# Some clients register unquoted paths with spaces. Stop before arguments or an icon index.
_EXECUTABLE = re.compile(r'^\s*(?:"([^"]+\.exe)"|([^"]+?\.exe))(?=$|\s|,)', re.IGNORECASE)


def _executable(command: str) -> str | None:
    if not isinstance(command, str):
        return None
    match = _EXECUTABLE.match(command)
    if not match:
        return None
    path = ntpath.expandvars(match[1] or match[2])
    try:
        os.stat(path)
    except (OSError, ValueError):
        return None
    return path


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


def _registered_clients(tree: int, access: int, wanted: str | None) -> Iterator[tuple[str, str]]:
    for key, subkey in _subkeys(tree, _CLIENTS, access):
        try:
            description = winreg.QueryValue(key, subkey)
        except OSError:
            description = subkey
        if not description or not isinstance(description, str):
            description = subkey
        if wanted is not None and wanted != description:
            continue
        try:
            path = _executable(winreg.QueryValue(key, rf"{subkey}\shell\open\command"))
        except OSError:
            continue
        if path:
            yield description, path


def _appx_browser(key: Any, app_id: str) -> tuple[str, str] | None:
    try:
        with winreg.OpenKey(key, rf"{app_id}\Application") as app:
            model = winreg.QueryValueEx(app, "AppUserModelID")[0]
            if not isinstance(model, str) or "DesktopBrowser" not in model:
                return None
            description = winreg.QueryValueEx(app, "ApplicationName")[0]
        if description != "DuckDuckGo":
            return None
        path = _executable(winreg.QueryValue(key, rf"{app_id}\shell\open\command"))
        if path:
            return description, path
    except OSError:
        pass
    return None


def _installations(name: str | None = None) -> Iterator[tuple[str, str]]:
    """Resolve valid installations in the same order for every query, without reading versions."""
    if name is not None and name not in POSSIBLE_BROWSER_NAMES:
        return
    wanted = POSSIBLE_BROWSER_NAMES[name] if name is not None else None
    yield from _registered_clients(winreg.HKEY_CURRENT_USER, winreg.KEY_READ, wanted)
    view = winreg.KEY_WOW64_32KEY if platform.architecture()[0] == OS.WIN32 else winreg.KEY_WOW64_64KEY
    yield from _registered_clients(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_READ | view, wanted)
    if name is None or name == "duckduckgo":
        for key, subkey in _subkeys(winreg.HKEY_CURRENT_USER, _CLASSES, winreg.KEY_READ):
            if subkey.startswith("AppX"):
                app = _appx_browser(key, subkey)
                if app:
                    yield app


def _details(description: str, path: str) -> Browser:
    return Browser(
        name=POSSIBLE_BROWSERS.get(description, "unknown"),
        description=description,
        version=_create_browser_version(path),
        location=path,
    )


def browsers() -> Iterator[Browser]:
    """Yield each distinct installation once, preferring user registrations."""
    seen: set[str] = set()
    for description, path in _installations():
        identity = ntpath.normcase(ntpath.normpath(path))
        if identity not in seen:
            seen.add(identity)
            yield _details(description, path)


def do_i_have_installed(name: str) -> bool:
    return next(_installations(name), None) is not None


def get_details_of(name: str) -> Browser | None:
    installation = next(_installations(name), None)
    return _details(*installation) if installation else None


def _default_firefox(prog_id: str) -> str:
    # Each Firefox channel has a separate ProgId and icon path.
    for tree in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(tree, rf"{_CLASSES}\{prog_id}\DefaultIcon") as key:
                path = _executable(winreg.QueryValue(key, ""))
        except OSError:
            continue
        if path:
            directory = ntpath.basename(ntpath.dirname(path))
            return directory if "firefox" in directory.lower() else "Mozilla Firefox"
    return NO_DEFAULT_BROWSER


def what_is_the_default_browser() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _USER_CHOICE) as key:
            prog_id = winreg.QueryValueEx(key, "ProgId")[0]
        if not isinstance(prog_id, str) or not prog_id:
            return NO_DEFAULT_BROWSER
        if prog_id.startswith(("FirefoxURL-", "FirefoxHTML-")):
            return _default_firefox(prog_id)
        if prog_id.startswith("AppX"):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CLASSES) as classes:
                app = _appx_browser(classes, prog_id)
                return app[0] if app else NO_DEFAULT_BROWSER
    except OSError:
        return NO_DEFAULT_BROWSER

    # IE.HTTP is a complete ProgId, while Chromium-based browsers may append a profile suffix.
    description = DEFAULT_BROWSER_DETAILS.get(prog_id) or DEFAULT_BROWSER_DETAILS.get(prog_id.partition(".")[0])
    if description is None:
        return "unknown"
    return description if do_i_have_installed(POSSIBLE_BROWSERS[description]) else NO_DEFAULT_BROWSER
