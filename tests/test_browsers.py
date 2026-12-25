"""Check public API dispatch and the host integration."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import installed_browsers as api
from installed_browsers.common import OS


@pytest.mark.parametrize("platform, module", [(OS.LINUX, "linux"), (OS.MAC, "mac"), (OS.WINDOWS, "windows")])
def test_browser_queries(monkeypatch: pytest.MonkeyPatch, platform: str, module: str) -> None:
    browser = api.Browser(name="chrome", description="Google Chrome", location="/example/chrome", version="123.0")
    backend = Mock()
    backend.browsers.return_value = iter([browser])
    backend.what_is_the_default_browser.return_value = "Google Chrome"
    backend.do_i_have_installed.return_value = True
    backend.get_details_of.return_value = browser
    monkeypatch.setattr(api, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(api, module, backend, raising=False)

    assert list(api.browsers()) == [browser]
    assert api.what_is_the_default_browser() == "Google Chrome"
    assert api.do_i_have_installed("chrome") is True
    backend.do_i_have_installed.assert_called_once_with("chrome")
    assert api.give_me_details_of("chrome") == browser
    assert api.get_version_of("chrome") == {"version": "123.0"}
    backend.get_details_of.assert_called_with("chrome")


def test_unknown_browser() -> None:
    assert api.do_i_have_installed("dummy_browser") is False
    assert api.give_me_details_of("dummy_browser") == "Browser is not installed."
    assert api.get_version_of("dummy_browser") == "Browser is not installed."


def test_unsupported_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "sys", SimpleNamespace(platform="unsupported"))
    assert list(api.browsers()) == [
        {
            "name": "exception",
            "description": "This operating system is not yet supported.",
            "version": "",
            "location": "",
        }
    ]
    assert api.do_i_have_installed("chrome") is False
    assert api.what_is_the_default_browser() == "No browser is set to default."
    assert api.give_me_details_of("chrome") == "Browser is not installed."
    assert api.get_version_of("chrome") == "Browser is not installed."


@pytest.mark.integration
def test_host_inventory() -> None:
    """Exercise native commands and APIs without assuming any particular browser is installed."""
    assert isinstance(api.what_is_the_default_browser(), str)
    for browser in api.browsers():
        assert browser.keys() == {"name", "description", "location", "version"}
        assert all(isinstance(value, str) for value in browser.values())
        location = Path(browser["location"])
        if browser["name"] == "safari":
            assert location.is_dir()
        else:
            assert location.is_file()
