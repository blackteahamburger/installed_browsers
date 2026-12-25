import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

import installed_browsers as api
from installed_browsers.common import NO_DEFAULT_BROWSER

if sys.platform != "linux":
    pytest.skip("Requires pyxdg and POSIX executable files", allow_module_level=True)


def program(path: Path, script: str) -> Path:
    path.write_text("#!/bin/sh\n" + script + "\n")
    path.chmod(0o755)
    return path


def desktop(directory: Path, filename: str, command: str, label: str = "Firefox") -> None:
    (directory / filename).write_text(f"[Desktop Entry]\nType=Application\nName={label}\nExec={command}\n")


@pytest.fixture
def directories(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    user, system = tmp_path / "user", tmp_path / "system"
    user.mkdir()
    system.mkdir()
    monkeypatch.setattr("installed_browsers.linux.BROWSER_LOCATIONS", (str(user), str(system)))
    monkeypatch.setenv("PATH", str(tmp_path))
    return user, system


@pytest.fixture
def firefox(tmp_path: Path) -> Path:
    return program(tmp_path / "firefox", 'test "$#" -eq 1 && test "$1" = --version && echo "Mozilla Firefox 124.0.1"')


@pytest.mark.parametrize(
    "name, filename, command",
    [
        ("chrome", "google-chrome.desktop", '"{binary}" --no-sandbox %U'),
        ("chromium", "chromium-browser.desktop", '"{binary}" %F'),
        ("firefox", "firefox_firefox.desktop", 'env BAMF_DESKTOP_FILE_HINT=/example "{binary}" %u'),
        ("msedge", "microsoft-edge.desktop", '"{binary}" %u --private-window'),
        ("vivaldi-stable", "vivaldi-stable.desktop", '"{binary}"'),
    ],
)
def test_location_and_version(
    directories: tuple[Path, Path], firefox: Path, name: str, filename: str, command: str
) -> None:
    binary = firefox.rename(firefox.with_name("Browser with spaces"))
    desktop(directories[0], filename, command.format(binary=binary), "Test Browser")
    expected = {"name": name, "description": "Test Browser", "version": "124.0.1", "location": str(binary)}
    assert list(api.browsers()) == [expected]
    assert api.do_i_have_installed(name) is True
    assert api.give_me_details_of(name) == expected
    assert api.get_version_of(name) == {"version": "124.0.1"}
    if name == "vivaldi-stable":
        assert api.give_me_details_of("vivaldi") == expected


@pytest.mark.parametrize("command", ["", "missing %u", "env X=1", '"unterminated', "./firefox %U"])
def test_invalid_command(directories: tuple[Path, Path], command: str) -> None:
    desktop(directories[0], "firefox.desktop", command)
    assert list(api.browsers()) == []
    assert api.do_i_have_installed("firefox") is False
    assert api.give_me_details_of("firefox") == "Browser is not installed."
    assert api.get_version_of("firefox") == "Browser is not installed."


@pytest.mark.parametrize(
    "script, version",
    [
        ('echo "Missing libexample.so.1" >&2\nexit 1', ""),
        ('echo "Firefox 123.4"\nexit 1', ""),
        ('echo "library.so"', ""),
        ('echo "warning: library.so" >&2\necho "Mozilla Firefox 124.0"', "124.0"),
        ('echo "Mozilla Firefox 128.2.0esr"', "128.2.0esr"),
    ],
)
def test_version_output(directories: tuple[Path, Path], tmp_path: Path, script: str, version: str) -> None:
    program(tmp_path / "firefox", script)
    desktop(directories[0], "firefox.desktop", "firefox %U")
    assert api.get_version_of("firefox") == {"version": version}


def test_only_probe_version_when_needed(directories: tuple[Path, Path], firefox: Path) -> None:
    desktop(directories[0], "firefox.desktop", "firefox %U")
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("firefox", 5)) as run:
        assert api.do_i_have_installed("firefox") is True
        run.assert_not_called()
        assert api.get_version_of("firefox") == {"version": ""}
        assert run.call_args.args[0] == (str(firefox), "--version")
        assert run.call_args.kwargs["timeout"] > 0


def test_bad_entry_does_not_hide_other_browsers(directories: tuple[Path, Path], firefox: Path) -> None:
    user, system = directories
    (user / "google-chrome.desktop").write_text("Invalid desktop file\n")
    desktop(user, "firefox.desktop", "missing")
    desktop(system, "firefox.desktop", str(firefox))
    assert [item["name"] for item in api.browsers()] == ["firefox"]


def test_directory_precedence_over_alias(directories: tuple[Path, Path], firefox: Path, tmp_path: Path) -> None:
    user, system = directories
    other = program(tmp_path / "system-firefox", 'echo "Mozilla Firefox 121.0"')
    desktop(user, "firefox_firefox.desktop", str(firefox), "User Firefox")
    desktop(system, "firefox.desktop", str(other), "System Firefox")
    (first,) = list(api.browsers())
    assert first["description"] == "User Firefox"
    assert api.give_me_details_of("firefox") == first
    assert api.get_version_of("firefox") == {"version": "124.0.1"}


@pytest.mark.parametrize("source", ["HOME", "XDG_DATA_HOME", "XDG_DATA_DIRS"])
def test_xdg_directories(tmp_path: Path, firefox: Path, source: str) -> None:
    # pyxdg resolves environment variables on import.
    env = os.environ.copy()
    env.update(HOME=str(tmp_path), PATH=str(tmp_path), PYTHONPATH=str(Path(api.__file__).resolve().parents[1]))
    env.pop("XDG_DATA_HOME", None)
    env.pop("XDG_DATA_DIRS", None)
    folder = tmp_path / ".local/share" if source == "HOME" else tmp_path / source
    if source != "HOME":
        env[source] = str(folder)
    (folder / "applications").mkdir(parents=True)
    desktop(folder / "applications", "fixture.desktop", str(firefox), "Fixture browser")
    program(tmp_path / "xdg-settings", "echo fixture.desktop")
    cmd = "import installed_browsers as api\nprint(api.what_is_the_default_browser())"
    output = subprocess.check_output([sys.executable, "-c", cmd], env=env, text=True, cwd=tmp_path, timeout=10)
    assert output.strip() == "Fixture browser"


@pytest.mark.parametrize(
    "script, expected",
    [
        (None, NO_DEFAULT_BROWSER),
        ("exit 0", NO_DEFAULT_BROWSER),
        ("exit 1", NO_DEFAULT_BROWSER),
        ("echo absent.desktop", NO_DEFAULT_BROWSER),
        ("echo firefox.desktop", "Firefox"),
    ],
)
def test_default_browser(
    directories: tuple[Path, Path], tmp_path: Path, firefox: Path, script: str | None, expected: str
) -> None:
    desktop(directories[0], "firefox.desktop", str(firefox))
    if script:
        program(tmp_path / "xdg-settings", script)
    assert api.what_is_the_default_browser() == expected
