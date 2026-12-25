import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Iterator

from xdg.BaseDirectory import xdg_data_dirs
from xdg.DesktopEntry import DesktopEntry
from xdg.Exceptions import Error as DesktopEntryError

from .common import NO_DEFAULT_BROWSER, Browser

# Desktop filenames vary across distributions and package formats.
POSSIBLE_BROWSERS = {
    "chrome": ("google-chrome",),
    "chromium": ("chromium", "chromium_chromium", "chromium-browser"),
    "firefox": ("firefox", "firefox_firefox"),
    "opera": ("opera",),
    "opera-beta": ("opera-beta",),
    "opera-developer": ("opera-developer",),
    "msedge": ("microsoft-edge",),
    "msedge-beta": ("microsoft-edge-beta",),
    "msedge-dev": ("microsoft-edge-dev",),
    "brave": ("brave-browser", "brave_brave"),
    "brave-beta": ("brave-browser-beta",),
    "brave-nightly": ("brave-browser-nightly",),
    "vivaldi-stable": ("vivaldi-stable",),
    "vivaldi-snapshot": ("vivaldi-snapshot",),
    "min": ("min",),
}

# pyxdg includes the user's data directory first, followed by XDG_DATA_DIRS.
BROWSER_LOCATIONS = tuple(
    os.path.join(directory, "applications")
    for directory in dict.fromkeys([*xdg_data_dirs, "/var/lib/snapd/desktop"])
    if os.path.isabs(directory)
)
VERSION_PATTERN = re.compile(r"(?<![\w.])\d+(?:\.\d+)+(?:esr|[ab]\d+)?\b")


def _output(*args: str) -> str:
    try:
        result = subprocess.run(
            args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=True, timeout=5
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""
    return result.stdout.strip()


def _executable(command: str) -> str | None:
    args = shlex.split(command)
    # Snap desktop entries often prefix the browser with "env NAME=value".
    if args and os.path.basename(args[0]) == "env":
        args = args[1:]
        while args and "=" in args[0]:
            args = args[1:]
    if not args or not args[0] or "=" in args[0]:
        return None
    executable = args[0].replace("%%", "%")
    if os.path.dirname(executable) and not os.path.isabs(executable):
        return None
    return shutil.which(executable)


def _find_entry(desktop_files: tuple[str, ...]) -> tuple[str, str] | None:
    """Find the first usable entry, giving directory precedence over filename aliases."""
    for directory in BROWSER_LOCATIONS:
        for filename in desktop_files:
            path = os.path.join(directory, filename)
            if not os.path.isfile(path):
                continue
            try:
                entry = DesktopEntry(path)
                if entry.getHidden():
                    continue
                executable = _executable(entry.getExec())
                description = entry.getName()
            except (DesktopEntryError, OSError, ValueError):
                continue
            if executable and description:
                return description, executable
    return None


def _lookup(name: str) -> tuple[str, str, str] | None:
    if name == "vivaldi":
        name = "vivaldi-stable"
    aliases = POSSIBLE_BROWSERS.get(name)
    if not aliases:
        return None
    entry = _find_entry(tuple(f"{alias}.desktop" for alias in aliases))
    return (name, *entry) if entry else None


def browsers() -> Iterator[Browser]:
    for name in POSSIBLE_BROWSERS:
        details = get_details_of(name)
        if details:
            yield details


def what_is_the_default_browser() -> str:
    filename = _output("xdg-settings", "get", "default-web-browser")
    if not filename.endswith(".desktop") or os.path.basename(filename) != filename:
        return NO_DEFAULT_BROWSER
    entry = _find_entry((filename,))
    return entry[0] if entry else NO_DEFAULT_BROWSER


def do_i_have_installed(name: str) -> bool:
    return _lookup(name) is not None


def get_details_of(name: str) -> Browser | None:
    found = _lookup(name)
    if not found:
        return None
    browser, description, executable = found
    match = VERSION_PATTERN.search(_output(executable, "--version"))
    return Browser(name=browser, description=description, version=match[0] if match else "", location=executable)
