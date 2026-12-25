"""Identify browsers registered with the host operating system."""

import sys
from collections.abc import Iterator
from typing import Protocol

from .common import NO_DEFAULT_BROWSER, OS, Browser, Version

__all__ = [
    "Browser",
    "browsers",
    "what_is_the_default_browser",
    "do_i_have_installed",
    "give_me_details_of",
    "get_version_of",
]


class _Backend(Protocol):
    def browsers(self) -> Iterator[Browser]: ...
    def what_is_the_default_browser(self) -> str: ...
    def do_i_have_installed(self, name: str) -> bool: ...
    def get_details_of(self, name: str) -> Browser | None: ...


def _backend() -> _Backend | None:
    match sys.platform:
        case OS.LINUX:
            from . import linux

            return linux
        case OS.MAC:
            from . import mac

            return mac
        case OS.WINDOWS:
            from . import windows

            return windows
        case _:
            return None


def browsers() -> Iterator[Browser]:
    """Yield registered browsers, excluding portable installations."""
    backend = _backend()
    if backend is None:
        yield Browser(
            name="exception", description="This operating system is not yet supported.", version="", location=""
        )
    else:
        yield from backend.browsers()


def what_is_the_default_browser() -> str:
    """Return the default browser description or a message if unavailable."""
    backend = _backend()
    return backend.what_is_the_default_browser() if backend else NO_DEFAULT_BROWSER


def do_i_have_installed(name: str) -> bool:
    """Check a browser key such as 'chrome' or 'firefox' without running a version probe."""
    backend = _backend()
    return backend is not None and backend.do_i_have_installed(name)


def give_me_details_of(name: str) -> Browser | str:
    """Return the first matching installation or 'Browser is not installed.'."""
    backend = _backend()
    details = backend.get_details_of(name) if backend else None
    return details if details is not None else "Browser is not installed."


def get_version_of(name: str) -> Version | str:
    """Return the selected browser's version, or the same missing-browser message as give_me_details_of."""
    details = give_me_details_of(name)
    if isinstance(details, str):
        return details
    return Version(version=details["version"])
