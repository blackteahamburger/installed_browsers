import os
import plistlib
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Iterator, NamedTuple
from xml.parsers.expat import ExpatError

from .common import NO_DEFAULT_BROWSER, Browser


class _Bundle(NamedTuple):
    identifier: str
    description: str
    version_key: str = "CFBundleShortVersionString"


POSSIBLE_BROWSERS = {
    "chrome": _Bundle("com.google.Chrome", "Google Chrome", "KSVersion"),
    "chrome-canary": _Bundle("com.google.Chrome.canary", "Google Chrome Canary", "KSVersion"),
    "chromium": _Bundle("org.chromium.Chromium", "Chromium"),
    "firefox": _Bundle("org.mozilla.firefox", "Firefox"),
    "firefox-developer": _Bundle("org.mozilla.firefoxdeveloperedition", "Firefox Developer Edition"),
    "firefox-nightly": _Bundle("org.mozilla.nightly", "Firefox Nightly"),
    "safari": _Bundle("com.apple.Safari", "Safari"),
    "opera": _Bundle("com.operasoftware.Opera", "Opera", "CFBundleVersion"),
    "opera-beta": _Bundle("com.operasoftware.OperaNext", "Opera Beta", "CFBundleVersion"),
    "opera-developer": _Bundle("com.operasoftware.OperaDeveloper", "Opera Developer", "CFBundleVersion"),
    "msedge": _Bundle("com.microsoft.edgemac", "Microsoft Edge", "CFBundleVersion"),
    "msedge-beta": _Bundle("com.microsoft.edgemac.Beta", "Microsoft Edge Beta", "CFBundleVersion"),
    "msedge-dev": _Bundle("com.microsoft.edgemac.Dev", "Microsoft Edge Dev", "CFBundleVersion"),
    "msedge-canary": _Bundle("com.microsoft.edgemac.Canary", "Microsoft Edge Canary", "CFBundleVersion"),
    "brave": _Bundle("com.brave.Browser", "Brave Browser", "CFBundleVersion"),
    "brave-beta": _Bundle("com.brave.Browser.beta", "Brave Browser Beta", "CFBundleVersion"),
    "brave-nightly": _Bundle("com.brave.Browser.nightly", "Brave Browser Nightly", "CFBundleVersion"),
    "vivaldi-stable": _Bundle("com.vivaldi.Vivaldi", "Vivaldi", "CFBundleVersion"),
    "vivaldi-snapshot": _Bundle("com.vivaldi.Vivaldi.snapshot", "Vivaldi Snapshot", "CFBundleVersion"),
    "min": _Bundle("com.electron.min", "Min", "CFBundleVersion"),
    "kosmik": _Bundle("paris.lithium.kosmik", "Kosmik"),
    "pale-moon": _Bundle("org.mozilla.pale*", "Pale Moon"),
    "arc": _Bundle("company.thebrowser.Browser", "Arc"),
    "shift": _Bundle("com.shift.browser", "Shift Browser"),
    "duckduckgo": _Bundle("com.duckduckgo.mobile.ios", "DuckDuckGo"),
}


def _load_plist(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file:
            data = plistlib.load(file)
    except (OSError, ValueError, ExpatError):
        return {}
    return data if isinstance(data, dict) else {}


def _text(data: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _find_bundles(name: str, bundle: _Bundle) -> Iterator[Browser]:
    query = f'kMDItemCFBundleIdentifier ==[c] "{bundle.identifier}"'
    try:
        result = subprocess.run(["mdfind", query], check=True, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return

    for path in result.stdout.splitlines():
        # Spotlight may still index a deleted or replaced application.
        contents = Path(path) / "Contents"
        info = _load_plist(contents / "Info.plist")
        identifier = _text(info, "CFBundleIdentifier")
        if not fnmatchcase(identifier.casefold(), bundle.identifier.casefold()):
            continue
        filename = _text(info, "CFBundleExecutable")
        if not filename or Path(filename).name != filename:
            continue
        executable = contents / "MacOS" / filename
        try:
            if not executable.is_file() or not os.access(executable, os.X_OK):
                continue
        except OSError:
            continue

        yield Browser(
            name=name,
            description=_text(info, "CFBundleDisplayName", "CFBundleName") or bundle.description,
            version=_text(info, bundle.version_key, "CFBundleShortVersionString", "CFBundleVersion"),
            location=path if name == "safari" else str(executable),
        )


def browsers() -> Iterator[Browser]:
    for name, bundle in POSSIBLE_BROWSERS.items():
        yield from _find_bundles(name, bundle)


def get_details_of(name: str) -> Browser | None:
    if name == "vivaldi":
        name = "vivaldi-stable"
    bundle = POSSIBLE_BROWSERS.get(name)
    return next(_find_bundles(name, bundle), None) if bundle else None


def do_i_have_installed(name: str) -> bool:
    return get_details_of(name) is not None


def what_is_the_default_browser() -> str:
    preferences = Path.home() / "Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist"
    handlers = _load_plist(preferences).get("LSHandlers")
    if not isinstance(handlers, list):
        return NO_DEFAULT_BROWSER

    for handler in reversed(handlers):
        if not isinstance(handler, dict) or handler.get("LSHandlerURLScheme") != "https":
            continue
        role = _text(handler, "LSHandlerRoleAll").casefold()
        if not role:
            continue
        for name, bundle in POSSIBLE_BROWSERS.items():
            if fnmatchcase(role, bundle.identifier.casefold()):
                # LaunchServices may retain a handler after the application was removed.
                return bundle.description if do_i_have_installed(name) else NO_DEFAULT_BROWSER
        return "Default browser is not supported."
    return NO_DEFAULT_BROWSER
