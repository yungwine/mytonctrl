from __future__ import annotations

import json
from pathlib import Path

import pytest

from mypylib.mypylib import MyPyClass
from mytoncore.models import Paths
from mytoncore.mytoncore import MyTonCore
from mytoninstaller import attach as attach_module
from tests.conftest import TestLocal

KEYS = {"client": b"client key", "server.pub": b"server pub", "liteserver.pub": b"liteserver pub"}


class Node:
    '''A node whose key files and console appear step by step, one step per wait of attach.'''

    def __init__(self, keys_dir: Path):
        self.keys_dir = keys_dir
        self.steps = []
        self.console_error: str | None = None

    def write_keys(self):
        self.keys_dir.mkdir(exist_ok=True)
        for name, content in KEYS.items():
            (self.keys_dir / name).write_bytes(content)

    def sleep(self, seconds: float):
        if not self.steps:
            raise AssertionError("attach waits for a node that is ready")
        self.steps.pop(0)()


@pytest.fixture()
def fresh_local(tmp_path) -> TestLocal:
    work_dir, temp_dir = tmp_path / "work", tmp_path / "tmp"
    return TestLocal(str(tmp_path / "mytoncore.py"), f"{work_dir}/", f"{temp_dir}/")


@pytest.fixture(autouse=True)
def paths(tmp_path, monkeypatch) -> Paths:
    paths = Paths(ton_keys=tmp_path / "ton-work" / "keys")
    monkeypatch.setattr(attach_module, "Paths", lambda: paths)
    return paths


@pytest.fixture(autouse=True)
def programs(monkeypatch) -> set[str]:
    programs = {"fift", "lite-client", "validator-engine-console"}
    monkeypatch.setattr(attach_module.shutil, "which", lambda name: f"/opt/ton/{name}" if name in programs else None)
    return programs


@pytest.fixture()
def node(tmp_path, monkeypatch) -> Node:
    node = Node(tmp_path / "node-db")

    def get_validator_config(self):
        if node.console_error is not None:
            raise Exception(node.console_error)
        return {}

    monkeypatch.setattr(MyTonCore, "GetValidatorConfig", get_validator_config)
    monkeypatch.setattr(attach_module.time, "sleep", node.sleep)
    return node


@pytest.fixture()
def events(monkeypatch) -> list[str]:
    events = []

    def fake_enable_vc_event(local, event_name):
        events.append(event_name)
        local.db["adnlAddr"] = "ADNL"
        local.save()

    monkeypatch.setattr(attach_module, "enable_vc_event", fake_enable_vc_event)
    return events


def _attach(local: MyPyClass, node: Node, telemetry: bool = True, node_host: str = "127.0.0.1") -> None:
    attach_module.attach(
        local, node.keys_dir, Path("/node/ton-global.config"), Path("/lib/fift"), Path("/share/smartcont"),
        node_host, 30002, 30003, telemetry,
    )


def _saved(local: MyPyClass) -> dict:
    return json.loads(Path(local.db_path).read_text())


def test_attach_to_a_ready_node(fresh_local, paths, node, events):
    node.write_keys()

    _attach(fresh_local, node)

    db = _saved(fresh_local)
    assert db["validatorConsole"] == {
        "addr": "127.0.0.1:30002",
        "appPath": "/opt/ton/validator-engine-console",
        "privKeyPath": str(paths.ton_keys / "client"),
        "pubKeyPath": str(paths.ton_keys / "server.pub"),
    }
    assert db["liteClient"] == {
        "appPath": "/opt/ton/lite-client",
        "configPath": "/node/ton-global.config",
        "liteServer": {"ip": "127.0.0.1", "port": 30003, "pubkeyPath": str(paths.ton_keys / "liteserver.pub")},
    }
    assert db["fift"] == {
        "appPath": "/opt/ton/fift",
        "libsPath": "/lib/fift",
        "smartcontsPath": "/share/smartcont",
    }
    assert db["config"]["logLevel"] == "debug"
    assert db["config"]["isLocaldbSaving"] is True
    assert db["sendTelemetry"] is True
    assert db["initialSync"] is True
    assert {path.name: path.read_bytes() for path in paths.ton_keys.iterdir()} == KEYS
    assert events == ["enableVC"]
    assert MyTonCore(fresh_local).get_paths() == Paths(global_config=Path("/node/ton-global.config"))


def test_attach_to_a_node_on_another_host(fresh_local, node, events):
    node.write_keys()

    _attach(fresh_local, node, node_host="node.example")

    db = _saved(fresh_local)
    assert db["validatorConsole"]["addr"] == "node.example:30002"
    assert db["liteClient"]["liteServer"]["ip"] == "node.example"
    assert events == ["enableVC"]


@pytest.mark.parametrize("name", ["fift", "lite-client", "validator-engine-console"])
def test_attach_without_a_ton_program(fresh_local, paths, node, events, programs, name):
    programs.remove(name)
    node.write_keys()

    with pytest.raises(Exception, match=f"{name} is not found in PATH"):
        _attach(fresh_local, node)

    assert events == []


def test_attach_waits_for_the_keys_and_the_console(fresh_local, paths, node, events):
    def keys_appear():
        assert _saved(fresh_local)["validatorConsole"]["addr"] == "127.0.0.1:30002"
        node.write_keys()
        node.console_error = "connection refused"

    def console_answers():
        assert events == []
        node.console_error = None

    node.steps = [keys_appear, console_answers]

    _attach(fresh_local, node)

    assert node.steps == []
    assert events == ["enableVC"]
    assert (paths.ton_keys / "client").read_bytes() == KEYS["client"]


def test_attach_when_the_node_keeps_its_keys_in_the_same_directory(fresh_local, paths, node, events):
    node.keys_dir = paths.ton_keys

    def keys_appear():
        assert events == []
        node.write_keys()

    node.steps = [keys_appear]

    _attach(fresh_local, node)

    assert node.steps == []
    assert {path.name: path.read_bytes() for path in paths.ton_keys.iterdir()} == KEYS
    assert events == ["enableVC"]


def test_second_start_changes_nothing(fresh_local, paths, node, events):
    node.write_keys()
    _attach(fresh_local, node)
    fresh_local.db["sendTelemetry"] = False
    fresh_local.db.pop("initialSync")
    fresh_local.save()
    before = _saved(fresh_local)
    node.console_error = "node is down"

    _attach(fresh_local, node)

    assert _saved(fresh_local) == before
    assert events == ["enableVC"]


def test_interrupted_attach_is_finished_by_the_next_start(fresh_local, paths, node, events, monkeypatch):
    node.write_keys()

    def fail(local, event_name):
        raise Exception("console timeout")

    with monkeypatch.context() as context:
        context.setattr(attach_module, "enable_vc_event", fail)
        with pytest.raises(Exception, match="console timeout"):
            _attach(fresh_local, node)

    _attach(fresh_local, node)
    assert events == ["enableVC"]


ARGUMENTS = [
    "--node-keys-dir", "/db", "--global-config", "/db/global", "--fift-libs-dir", "/libs",
    "--smartcont-dir", "/smartcont", "--console-port", "30002", "--liteserver-port", "30003",
]


def test_arguments(monkeypatch, fresh_local):
    calls = []
    monkeypatch.setattr(attach_module, "attach", lambda *args: calls.append(args))
    monkeypatch.setattr(attach_module, "MyPyClass", lambda name: (name, fresh_local))
    command = ["attach", *ARGUMENTS]

    monkeypatch.setattr("sys.argv", command)
    attach_module._main()
    monkeypatch.setattr("sys.argv", command + ["--node-host", "10.0.0.1", "--no-telemetry"])
    attach_module._main()

    core = ("mytoncore.py", fresh_local)
    assert calls == [
        (core, Path("/db"), Path("/db/global"), Path("/libs"), Path("/smartcont"), "127.0.0.1", 30002, 30003, True),
        (core, Path("/db"), Path("/db/global"), Path("/libs"), Path("/smartcont"), "10.0.0.1", 30002, 30003, False),
    ]


@pytest.mark.parametrize("missing", ARGUMENTS[::2])
def test_required_arguments(missing, capsys):
    index = ARGUMENTS.index(missing)
    with pytest.raises(SystemExit):
        attach_module._parse_args(ARGUMENTS[:index] + ARGUMENTS[index + 2:])
    assert f"the following arguments are required: {missing}" in capsys.readouterr().err
