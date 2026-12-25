import plistlib
import subprocess
from pathlib import Path

import pytest

from installed_browsers import mac
from installed_browsers.common import NO_DEFAULT_BROWSER


@pytest.fixture
def spotlight(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Path]]:
    paths: dict[str, list[Path]] = {}

    def mdfind(
        args: list[str], *, check: bool, capture_output: bool, text: bool, timeout: float
    ) -> subprocess.CompletedProcess[str]:
        assert args[0] == "mdfind"
        assert check and capture_output and text and timeout > 0
        output = "\n".join(
            str(path)
            for identifier, matches in paths.items()
            if args[1] == f'kMDItemCFBundleIdentifier ==[c] "{identifier}"'
            for path in matches
        )
        return subprocess.CompletedProcess(args, 0, output)

    monkeypatch.setattr(mac.subprocess, "run", mdfind)
    return paths


@pytest.fixture
def preferences(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / "Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist"
    path.parent.mkdir(parents=True)
    return path


def install(path: Path, identifier: str, **metadata: object) -> Path:
    contents = path / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    executable = contents / "MacOS/browser"
    executable.touch(mode=0o755)
    info = {"CFBundleExecutable": "browser", "CFBundleIdentifier": identifier, **metadata}
    (contents / "Info.plist").write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
    return executable


@pytest.mark.parametrize(
    "name, identifier, key",
    [
        ("chrome", "com.google.Chrome", "KSVersion"),
        ("firefox", "org.mozilla.firefox", "CFBundleShortVersionString"),
        ("safari", "com.apple.Safari", "CFBundleShortVersionString"),
        ("msedge", "com.microsoft.edgemac", "CFBundleVersion"),
        ("vivaldi", "com.vivaldi.Vivaldi", "CFBundleVersion"),
    ],
)
def test_lookup(tmp_path: Path, spotlight: dict[str, list[Path]], name: str, identifier: str, key: str) -> None:
    app = tmp_path / "My Browser.app"
    spotlight[identifier] = [tmp_path / "Deleted.app", app]
    executable = install(app, identifier, CFBundleDisplayName="Display", CFBundleName="Name", **{key: "123.4.5"})
    details = {
        "name": "vivaldi-stable" if name == "vivaldi" else name,
        "description": "Display",
        "version": "123.4.5",
        "location": str(app if name == "safari" else executable),
    }
    assert mac.do_i_have_installed(name) is True
    assert mac.get_details_of(name) == details
    assert list(mac.browsers()) == [details]


@pytest.mark.parametrize(
    "metadata, expected",
    [
        ({"KSVersion": "123.4", "CFBundleShortVersionString": "1.0"}, "123.4"),
        ({"CFBundleShortVersionString": "123.4", "CFBundleVersion": "90"}, "123.4"),
        ({"KSVersion": [], "CFBundleVersion": "123.4"}, "123.4"),
        ({}, ""),
    ],
)
def test_version_fallback(
    tmp_path: Path, spotlight: dict[str, list[Path]], metadata: dict[str, object], expected: str
) -> None:
    app = tmp_path / "Chrome.app"
    spotlight["com.google.Chrome"] = [app]
    install(app, "com.google.chrome", **metadata)
    details = mac.get_details_of("chrome")
    assert details is not None
    assert details["version"] == expected
    assert details["description"] == "Google Chrome"


def test_ignore_invalid_hits(tmp_path: Path, spotlight: dict[str, list[Path]]) -> None:
    deleted, corrupt, stale, invalid, missing, valid = (tmp_path / f"{i}.app" for i in range(6))
    spotlight["com.google.Chrome"] = [deleted, corrupt, stale, invalid, missing]
    spotlight["org.mozilla.firefox"] = [valid]
    install(corrupt, "com.google.Chrome")
    (corrupt / "Contents/Info.plist").write_bytes(b'<?xml version="1.0"?><plist><dict>')
    install(stale, "com.other.app")
    install(invalid, "com.google.Chrome", CFBundleExecutable=[])
    install(missing, "com.google.Chrome").unlink()
    install(valid, "org.mozilla.firefox", CFBundleName="Firefox")
    assert mac.do_i_have_installed("chrome") is False
    assert mac.get_details_of("unknown") is None
    assert [item["name"] for item in mac.browsers()] == ["firefox"]


@pytest.mark.parametrize(
    "error", [FileNotFoundError(), subprocess.TimeoutExpired("mdfind", 5), subprocess.CalledProcessError(1, "mdfind")]
)
def test_spotlight_error(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(mac.subprocess, "run", fail)
    assert mac.get_details_of("chrome") is None


@pytest.mark.parametrize(
    "identifier, role, expected",
    [
        ("org.mozilla.firefox", "org.mozilla.firefox", "Firefox"),
        ("com.google.Chrome", "com.google.Chrome", "Google Chrome"),
        ("org.mozilla.pale*", "org.mozilla.Pale Moon", "Pale Moon"),
    ],
)
def test_default_checks_installation(
    tmp_path: Path, preferences: Path, spotlight: dict[str, list[Path]], identifier: str, role: str, expected: str
) -> None:
    app = tmp_path / "Default.app"
    spotlight[identifier] = [app]
    executable = install(app, role)
    preferences.write_bytes(plistlib.dumps({"LSHandlers": [{"LSHandlerURLScheme": "https", "LSHandlerRoleAll": role}]}))
    assert mac.what_is_the_default_browser() == expected
    executable.unlink()
    assert mac.what_is_the_default_browser() == NO_DEFAULT_BROWSER


@pytest.mark.parametrize(
    "data",
    [
        b"corrupt",
        plistlib.dumps([]),
        plistlib.dumps({}),
        plistlib.dumps({"LSHandlers": [{"LSHandlerURLScheme": "https", "LSHandlerRoleAll": ""}]}),
        plistlib.dumps({"LSHandlers": [1, {}, {"LSHandlerURLScheme": "https"}]}),
    ],
)
def test_missing_or_invalid_preferences(preferences: Path, data: bytes) -> None:
    assert mac.what_is_the_default_browser() == NO_DEFAULT_BROWSER
    preferences.write_bytes(data)
    assert mac.what_is_the_default_browser() == NO_DEFAULT_BROWSER


def test_unsupported_default(preferences: Path) -> None:
    handler = {"LSHandlerURLScheme": "https", "LSHandlerRoleAll": "org.unknown"}
    preferences.write_bytes(plistlib.dumps({"LSHandlers": [handler]}))
    assert mac.what_is_the_default_browser() == "Default browser is not supported."
