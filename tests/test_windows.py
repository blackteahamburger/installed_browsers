"""Test registry discovery on every platform without consulting the host registry."""

import ntpath
import os
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from installed_browsers import windows

CLIENTS = r"Software\Clients\StartMenuInternet"
CHOICE = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
CLASSES = r"Software\Classes"
NO_DEFAULT = "No browser is set to default."
EDGE = dict(name="msedge", description="Microsoft Edge", version="1.2.3.4", location=r"C:\Edge\msedge.exe")
DUCK = dict(name="duckduckgo", description="DuckDuckGo", version="1.2.3.4", location=r"C:\Apps\DuckDuckGo.exe")
OTHER = dict(name="unknown", description="Custom Browser", version="1.2.3.4", location=r"C:\User\browser.exe")
OTHER_SYSTEM = dict(OTHER, location=r"C:\System\browser.exe")

RegistryKey = tuple[str, str]
Record = dict[str, str]


class Registry:
    HKEY_CURRENT_USER = "user"
    HKEY_LOCAL_MACHINE = "machine"
    KEY_READ, KEY_WOW64_32KEY, KEY_WOW64_64KEY = 0x20019, 0x200, 0x100
    REG_SZ, REG_EXPAND_SZ = 1, 2
    ExpandEnvironmentStrings = staticmethod(ntpath.expandvars)

    def __init__(self) -> None:
        self.keys: dict[RegistryKey, dict[str, str | None]] = {}
        self.expandable: set[RegistryKey] = set()
        self.files: set[str] = set()
        self.opened: list[tuple[str, str, int]] = []
        self.version = Mock(return_value={"FileVersionMS": 0x10002, "FileVersionLS": 0x30004})

    def OpenKey(self, tree: str | RegistryKey, path: str, access: int = KEY_READ) -> nullcontext[RegistryKey]:
        if isinstance(tree, tuple):
            tree, base = tree
            path = rf"{base}\{path}"
        self.opened.append((tree, path, access))
        if (tree, path) not in self.keys:
            raise FileNotFoundError(path)
        return nullcontext((tree, path))

    def EnumKey(self, key: RegistryKey, index: int) -> str:
        tree, path = key
        names = [ntpath.basename(p) for t, p in self.keys if t == tree and ntpath.dirname(p) == path]
        if index >= len(names):
            raise OSError("End of enumeration")
        return names[index]

    def QueryValue(self, key: RegistryKey, subkey: str) -> str | None:
        tree, path = key
        if subkey:
            path = rf"{path}\{subkey}"
        value, kind = self.QueryValueEx((tree, path), "")
        if kind != self.REG_SZ:
            raise OSError("QueryValue cannot read REG_EXPAND_SZ")
        return value

    def QueryValueEx(self, key: RegistryKey, name: str | None) -> tuple[str | None, int]:
        name = name or ""
        if key not in self.keys or name not in self.keys[key]:
            raise FileNotFoundError(name)
        return self.keys[key][name], self.REG_EXPAND_SZ if key in self.expandable else self.REG_SZ

    def isfile(self, path: str) -> bool:
        return ntpath.normcase(path) in self.files

    def clients(self, tree: str, records: list[Record]) -> None:
        self.keys[tree, CLIENTS] = {}
        for index, record in enumerate(records):
            key = rf"{CLIENTS}\Browser{index}"
            self.keys[tree, key] = {"": record["description"]}
            self.keys[tree, rf"{key}\shell\open\command"] = {"": record["location"]}
            self.files.add(ntpath.normcase(record["location"]))

    def appx(self, app_id: str, record: Record) -> None:
        key = rf"{CLASSES}\{app_id}"
        self.keys["user", CLASSES] = {}
        self.keys["user", key] = {}
        self.keys["user", rf"{key}\Application"] = {
            "AppUserModelID": "DuckDuckGo.DesktopBrowser_123!App",
            "ApplicationName": record["description"],
        }
        self.keys["user", rf"{key}\shell\open\command"] = {"": f'"{record["location"]}" "%1"'}
        self.files.add(ntpath.normcase(record["location"]))


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> Registry:
    registry = Registry()
    api = SimpleNamespace(
        GetFileVersionInfo=registry.version, HIWORD=lambda value: value >> 16, LOWORD=lambda value: value & 0xFFFF
    )
    monkeypatch.setattr(windows, "winreg", registry)
    monkeypatch.setattr(windows, "win32api", api)
    monkeypatch.setattr(windows, "os", SimpleNamespace(path=SimpleNamespace(isfile=registry.isfile)))
    monkeypatch.setattr(windows, "platform", SimpleNamespace(architecture=lambda: ("64bit", "")))
    return registry


@pytest.mark.parametrize(
    ("user", "machine", "appx", "expected"),
    [
        pytest.param([], [], [], [], id="empty"),
        pytest.param([], [EDGE], [], [EDGE], id="machine-only"),
        pytest.param([OTHER], [], [], [OTHER], id="user-only"),
        pytest.param([OTHER], [EDGE], [], [OTHER, EDGE], id="no-overlap"),
        pytest.param([OTHER], [OTHER, EDGE], [], [OTHER, EDGE], id="partial-overlap"),
        pytest.param([EDGE], [EDGE], [], [EDGE], id="same-installation"),
        pytest.param([OTHER], [OTHER_SYSTEM], [], [OTHER, OTHER_SYSTEM], id="distinct-paths"),
        pytest.param([EDGE, EDGE], [DUCK, DUCK], [DUCK], [EDGE, DUCK], id="repeated-entries"),
        pytest.param([DUCK], [], [DUCK], [DUCK], id="appx-overlap"),
        pytest.param([], [EDGE], [DUCK], [EDGE, DUCK], id="appx-after-machine"),
        pytest.param([EDGE], [dict(EDGE, location=EDGE["location"].lower())], [], [EDGE], id="path-case"),
    ],
)
def test_windows_browser_enumeration(
    registry: Registry, user: list[Record], machine: list[Record], appx: list[Record], expected: list[Record]
) -> None:
    registry.clients("user", user)
    registry.clients("machine", machine)
    for index, record in enumerate(appx):
        registry.appx(f"AppX{index}", record)
    assert list(windows.browsers()) == expected
    assert registry.version.call_count == len(expected)
    assert [entry for entry in registry.opened if entry[1] == CLIENTS] == [
        ("user", CLIENTS, registry.KEY_READ),
        ("machine", CLIENTS, registry.KEY_READ | registry.KEY_WOW64_64KEY),
    ]


def test_single_browser_prefers_user_and_skips_unrelated_versions(registry: Registry) -> None:
    registry.clients("user", [OTHER, EDGE])
    registry.clients("machine", [dict(EDGE, location=r"C:\System\msedge.exe")])
    assert windows.do_i_have_installed("msedge") is True
    registry.version.assert_not_called()
    details = windows.get_details_of("msedge")
    assert details is not None
    assert details == EDGE
    registry.version.assert_called_once_with(EDGE["location"], "\\")
    assert all(tree == "user" and path.startswith(CLIENTS) for tree, path, _ in registry.opened)


@pytest.mark.parametrize(
    ("user_name", "machine_name"), [("Edge Personal", "Microsoft Edge"), ("Microsoft Edge", "Google Chrome")]
)
def test_queries_agree_when_registrations_disagree_on_name(
    registry: Registry, user_name: str, machine_name: str
) -> None:
    registry.clients("user", [dict(EDGE, description=user_name)])
    registry.clients("machine", [dict(EDGE, description=machine_name)])
    assert list(windows.browsers()) == [EDGE]
    assert windows.do_i_have_installed("msedge") is True
    assert windows.get_details_of("msedge") == EDGE
    assert windows.do_i_have_installed("chrome") is False
    assert windows.get_details_of("chrome") is None


def test_alias_does_not_change_which_installation_is_first(registry: Registry) -> None:
    machine_edge = dict(EDGE, location=r"C:\Machine\msedge.exe")
    alias = dict(machine_edge, description="Edge Personal")
    registry.clients("user", [alias, EDGE])
    registry.clients("machine", [machine_edge])
    assert list(windows.browsers()) == [EDGE, machine_edge]
    assert windows.get_details_of("msedge") == EDGE


@pytest.mark.parametrize(
    ("group", "associations", "expected"),
    [
        ("FileAssociations", {".pdf": "Drive.pdf", ".mp4": "Drive.mp4"}, []),
        ("URLAssociations", {"mailto": "Mail"}, []),
        ("URLAssociations", {"http": "", "https": None}, []),
        ("URLAssociations", {"http": "Web"}, [OTHER]),
        ("URLAssociations", {"https": "Web"}, [OTHER]),
        ("FileAssociations", {".html": "Web"}, [OTHER]),
        ("FileAssociations", {".htm": "Web"}, [OTHER]),
    ],
)
def test_unknown_client_capabilities(
    registry: Registry, group: str, associations: dict[str, str | None], expected: list[Record]
) -> None:
    registry.clients("user", [OTHER])
    capabilities = rf"{CLIENTS}\Browser0\Capabilities"
    registry.keys["user", capabilities] = {}
    registry.keys["user", rf"{capabilities}\{group}"] = associations
    assert list(windows.browsers()) == expected


def test_inaccessible_capabilities_do_not_hide_other_clients(
    registry: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry.clients("user", [OTHER, EDGE])
    open_key = registry.OpenKey

    def open_accessible_key(
        tree: str | RegistryKey, path: str, access: int = Registry.KEY_READ
    ) -> nullcontext[RegistryKey]:
        if path.endswith(r"\Capabilities"):
            raise PermissionError(path)
        return open_key(tree, path, access)

    monkeypatch.setattr(registry, "OpenKey", open_accessible_key)
    assert list(windows.browsers()) == [EDGE]


def test_none_does_not_select_first_installation(registry: Registry) -> None:
    registry.clients("user", [EDGE])
    assert windows.do_i_have_installed(None) is False  # type: ignore[arg-type]
    assert windows.get_details_of(None) is None  # type: ignore[arg-type]
    registry.version.assert_not_called()


def test_missing_registrations(registry: Registry) -> None:
    assert windows.what_is_the_default_browser() == NO_DEFAULT
    assert windows.do_i_have_installed("msedge") is False
    assert windows.do_i_have_installed("dummy_browser") is False
    assert windows.get_details_of("msedge") is None
    assert list(windows.browsers()) == []


def test_stale_registration(registry: Registry) -> None:
    registry.clients("machine", [EDGE])
    registry.files.clear()
    registry.keys["user", CHOICE] = {"ProgId": "MSEdgeHTM"}
    assert list(windows.browsers()) == []
    assert windows.get_details_of("msedge") is None
    assert windows.do_i_have_installed("msedge") is False
    assert windows.what_is_the_default_browser() == NO_DEFAULT


def test_directory_is_not_an_executable(registry: Registry, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    directory = tmp_path / "msedge.exe"
    directory.mkdir()
    monkeypatch.setattr(windows, "os", os)
    registry.clients("machine", [dict(EDGE, location=str(directory))])
    registry.keys["user", CHOICE] = {"ProgId": "MSEdgeHTM"}
    assert list(windows.browsers()) == []
    assert windows.do_i_have_installed("msedge") is False
    assert windows.what_is_the_default_browser() == NO_DEFAULT


def test_unreadable_version_preserves_other_clients(registry: Registry) -> None:
    registry.clients("user", [OTHER, EDGE])
    registry.version.side_effect = [OSError("No version resource"), registry.version.return_value]
    assert list(windows.browsers()) == [dict(OTHER, version=""), EDGE]


@pytest.mark.parametrize(
    ("command", "expandable"),
    [
        (r'"%BROWSER_HOME%\msedge.exe" "%1"', False),
        (r'"%BROWSER_HOME%\msedge.exe" "%1"', True),
        (r'C:\Program Files\Edge\msedge.exe --url "%1"', False),
    ],
)
def test_command_with_arguments(
    registry: Registry, monkeypatch: pytest.MonkeyPatch, command: str, expandable: bool
) -> None:
    monkeypatch.setenv("BROWSER_HOME", r"C:\Program Files\Edge")
    edge = dict(EDGE, location=r"C:\Program Files\Edge\msedge.exe")
    registry.clients("user", [edge])
    key = ("user", rf"{CLIENTS}\Browser0\shell\open\command")
    registry.keys[key][""] = command
    if expandable:
        registry.expandable.add(key)
    assert windows.do_i_have_installed("msedge") is True
    assert windows.get_details_of("msedge") == edge
    assert list(windows.browsers()) == [edge]


@pytest.mark.parametrize("command", [None, "", '"unclosed.exe', "invalid"])
def test_malformed_command_does_not_stop_enumeration(registry: Registry, command: str | None) -> None:
    registry.clients("user", [OTHER, EDGE])
    registry.keys["user", rf"{CLIENTS}\Browser0\shell\open\command"][""] = command
    assert list(windows.browsers()) == [EDGE]


def test_failed_environment_expansion_skips_one_command(registry: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    registry.clients("user", [OTHER, EDGE])
    monkeypatch.setattr(registry, "ExpandEnvironmentStrings", Mock(side_effect=[OSError(), EDGE["location"]]))
    assert list(windows.browsers()) == [EDGE]


def test_duckduckgo_appx(registry: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    registry.appx("AppXOther", OTHER)
    registry.appx("AppXDuck", DUCK)
    monkeypatch.setenv("BROWSER_HOME", r"C:\Apps")
    command = ("user", rf"{CLASSES}\AppXDuck\shell\open\command")
    registry.keys[command][""] = r'"%BROWSER_HOME%\DuckDuckGo.exe" "%1"'
    registry.expandable.add(command)
    registry.keys["user", CHOICE] = {"ProgId": "AppXDuck"}
    assert windows.what_is_the_default_browser() == "DuckDuckGo"
    assert windows.do_i_have_installed("duckduckgo") is True
    assert windows.get_details_of("duckduckgo") == DUCK
    assert list(windows.browsers()) == [DUCK]
    registry.files.clear()
    assert windows.do_i_have_installed("duckduckgo") is False
    assert windows.what_is_the_default_browser() == NO_DEFAULT


def test_unknown_appx_default_is_distinct_from_missing(registry: Registry) -> None:
    registry.appx("AppXOther", OTHER)
    registry.keys["user", rf"{CLASSES}\AppXOther\Application"]["AppUserModelID"] = "Vendor.DesktopBrowser_123!App"
    registry.keys["user", CHOICE] = {"ProgId": "AppXOther"}
    assert windows.what_is_the_default_browser() == "unknown"
    assert list(windows.browsers()) == []
    registry.files.clear()
    assert windows.what_is_the_default_browser() == NO_DEFAULT


def test_incomplete_appx_default(registry: Registry) -> None:
    registry.appx("AppXDuck", DUCK)
    del registry.keys["user", rf"{CLASSES}\AppXDuck\Application"]["ApplicationName"]
    registry.keys["user", CHOICE] = {"ProgId": "AppXDuck"}
    assert windows.what_is_the_default_browser() == NO_DEFAULT
    assert not windows.do_i_have_installed("duckduckgo")


@pytest.mark.parametrize(
    ("prog_id", "description"),
    [
        ("IE.HTTP", "Internet Explorer"),
        ("MSEdgeHTM", "Microsoft Edge"),
        ("ChromeSSHTM.308046B0AF4A39CB", "Google Chrome Canary"),
        ("Min", "Min"),
        ("ShiftHTM", "Shift Browser"),
    ],
)
def test_default_browser(registry: Registry, prog_id: str, description: str) -> None:
    registry.keys["user", CHOICE] = {"ProgId": prog_id}
    registry.clients("machine", [dict(OTHER, description=description)])
    assert windows.what_is_the_default_browser() == description
    registry.version.assert_not_called()


@pytest.mark.parametrize("tree", ["user", "machine"])
def test_default_firefox(registry: Registry, tree: str, monkeypatch: pytest.MonkeyPatch) -> None:
    path = r"C:\Program Files\Firefox Developer Edition\firefox.exe"
    monkeypatch.setenv("BROWSER_HOME", ntpath.dirname(path))
    registry.keys["user", CHOICE] = {"ProgId": "FirefoxURL-123"}
    icon = (tree, rf"{CLASSES}\FirefoxURL-123\DefaultIcon")
    registry.keys[icon] = {"": r'"%BROWSER_HOME%\firefox.exe",0'}
    registry.expandable.add(icon)
    registry.files.add(ntpath.normcase(path))
    assert windows.what_is_the_default_browser() == "Firefox Developer Edition"
    registry.files.clear()
    assert windows.what_is_the_default_browser() == NO_DEFAULT


@pytest.mark.parametrize(
    ("description", "icon"),
    [
        ("Firefox Developer Edition", r"C:\Vendor\bin\firefox.exe"),
        ("Firefox Nightly", r"C:\Vendor\nightly.ico"),
        ("Firefox Nightly", r"C:\Mozilla Firefox\firefox.exe"),
    ],
)
def test_firefox_command_identifies_channel_before_icon(
    registry: Registry, monkeypatch: pytest.MonkeyPatch, description: str, icon: str
) -> None:
    monkeypatch.setenv("BROWSER_HOME", r"C:\Vendor\bin")
    registry.clients("machine", [dict(OTHER, description=description, location=r"C:\Vendor\bin\firefox.exe")])
    registry.keys["user", CHOICE] = {"ProgId": "FirefoxHTML-123"}
    command = ("machine", rf"{CLASSES}\FirefoxHTML-123\shell\open\command")
    registry.keys[command] = {"": r'"%BROWSER_HOME%\firefox.exe" -osint -url "%1"'}
    registry.expandable.add(command)
    registry.keys["machine", rf"{CLASSES}\FirefoxHTML-123\DefaultIcon"] = {"": f'"{icon}",0'}
    registry.files.add(ntpath.normcase(icon))
    assert windows.what_is_the_default_browser() == description
    registry.version.assert_not_called()


def test_stale_firefox_command_does_not_fall_back_to_valid_icon(registry: Registry) -> None:
    registry.keys["user", CHOICE] = {"ProgId": "FirefoxURL-123"}
    prefix = rf"{CLASSES}\FirefoxURL-123"
    registry.keys["user", rf"{prefix}\shell\open\command"] = {"": r"C:\Removed\firefox.exe"}
    registry.keys["machine", rf"{prefix}\DefaultIcon"] = {"": r"C:\Mozilla Firefox\firefox.exe,0"}
    registry.files.add(ntpath.normcase(r"C:\Mozilla Firefox\firefox.exe"))
    assert windows.what_is_the_default_browser() == NO_DEFAULT


@pytest.mark.parametrize(
    ("path", "expected"),
    [(r"C:\Custom\firefox.exe", "Mozilla Firefox"), (r"C:\Firefox Nightly\bin\firefox.exe", "Firefox Nightly")],
)
def test_firefox_without_client_registration(registry: Registry, path: str, expected: str) -> None:
    registry.keys["user", CHOICE] = {"ProgId": "FirefoxURL-123"}
    registry.keys["machine", rf"{CLASSES}\FirefoxURL-123\shell\open\command"] = {"": f'"{path}" "%1"'}
    registry.files.add(ntpath.normcase(path))
    assert windows.what_is_the_default_browser() == expected


@pytest.mark.parametrize(
    ("choice", "expected"), [({}, NO_DEFAULT), ({"ProgId": ""}, NO_DEFAULT), ({"ProgId": "Other-URL"}, "unknown")]
)
def test_missing_or_unrecognized_default(registry: Registry, choice: dict[str, str | None], expected: str) -> None:
    registry.keys["user", CHOICE] = choice
    assert windows.what_is_the_default_browser() == expected


def test_missing_values_do_not_hide_other_clients(registry: Registry) -> None:
    registry.clients("user", [OTHER, EDGE])
    del registry.keys["user", rf"{CLIENTS}\Browser0\shell\open\command"]
    registry.keys["user", rf"{CLIENTS}\Browser0"].clear()
    registry.keys["user", rf"{CLIENTS}\Browser1"][""] = ""
    registry.appx("AppXRemoved", OTHER)
    del registry.keys["user", rf"{CLASSES}\AppXRemoved\Application"]
    registry.appx("AppXUnrelated", OTHER)
    registry.keys["user", rf"{CLASSES}\AppXUnrelated\Application"]["AppUserModelID"] = "Other"
    assert list(windows.browsers()) == [dict(EDGE, description="Browser1", name="unknown")]


def test_32bit_registry_view(registry: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows.platform, "architecture", lambda: ("32bit", ""))
    registry.clients("machine", [EDGE])
    assert windows.get_details_of("msedge") == EDGE
    assert ("machine", CLIENTS, registry.KEY_READ | registry.KEY_WOW64_32KEY) in registry.opened
