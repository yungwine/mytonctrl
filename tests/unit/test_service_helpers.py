from __future__ import annotations

from types import SimpleNamespace

import pytest

from mytoncore import telemetry
from mytoninstaller import utils as installer_utils
from mytonctrl import utils


def _completed(stdout: str) -> SimpleNamespace:
    return SimpleNamespace(stdout=stdout.encode(), stderr=b"", returncode=0)


@pytest.fixture()
def no_external_programs(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError(f"external program started: {args}")

    monkeypatch.setattr(utils.subprocess, "run", fail)
    monkeypatch.setattr(utils.os, "system", fail)


def test_service_helpers_without_systemctl(no_systemctl, no_external_programs, local, monkeypatch):
    monkeypatch.setattr(utils.platform, "system", lambda: "Linux")

    assert utils.has_systemctl() is False
    assert utils.get_service_status("mytoncore") is False
    assert utils.get_service_uptime("mytoncore") is None
    assert telemetry.get_service_pid("validator") is None
    assert telemetry.get_validator_process_info() is None
    assert installer_utils.get_ton_storage_port(local) is None


def test_service_helpers_with_systemctl(monkeypatch, local):
    monkeypatch.setattr(utils.platform, "system", lambda: "Linux")
    commands = []
    monkeypatch.setattr(utils.os, "system", lambda command: commands.append(command) or 0)

    def fake_run(args, **kwargs):
        commands.append(" ".join(args))
        if args[1] == "cat":
            return _completed("ExecStart = /usr/bin/ton/tonutils-storage -api 127.0.0.1:5555\n")
        if "MainPID" in args[-1]:
            return _completed("MainPID=77\n")
        return _completed("ExecMainStartTimestampMonotonic=5000000\n")

    monkeypatch.setattr(utils.subprocess, "run", fake_run)
    monkeypatch.setattr(utils.psutil, "boot_time", lambda: 1000)
    monkeypatch.setattr(utils.time, "time", lambda: 1105)

    assert utils.get_service_status("mytoncore") is True
    assert utils.get_service_uptime("mytoncore") == 100
    assert telemetry.get_service_pid("validator") == 77
    assert installer_utils.get_ton_storage_port(local) == 5555
    assert commands == [
        "systemctl is-active --quiet mytoncore",
        "systemctl show mytoncore --property=ExecMainStartTimestampMonotonic",
        "systemctl show validator --property=MainPID",
        "systemctl cat ton_storage.service",
    ]


def test_openbsd_status_does_not_need_systemctl(no_systemctl, monkeypatch):
    commands = []
    monkeypatch.setattr(utils.platform, "system", lambda: "OpenBSD")
    monkeypatch.setattr(utils.os, "system", lambda command: commands.append(command) or 0)

    assert utils.get_service_status("mytoncore") is True
    assert commands == ["rcctl check mytoncore"]


def test_require_systemctl(monkeypatch):
    utils.require_systemctl()
    monkeypatch.setattr(utils, "has_systemctl", lambda: False)
    with pytest.raises(Exception, match="^systemctl not found"):
        utils.require_systemctl()
