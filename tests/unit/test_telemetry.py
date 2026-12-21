from types import SimpleNamespace

import pytest

from mytoncore import telemetry
from mytoncore.telemetry import build_telemetry_payload, get_db_stats, get_validator_disk_name


def _fake_df(output: bytes):
    def fake_run(*args, **kwargs):
        return SimpleNamespace(stdout=output)
    return fake_run


def test_get_validator_disk_name_parses_device(monkeypatch):
    df_output = (
        b"Filesystem      Size  Used Avail Use% Mounted on\n"
        b"/dev/sda1       100G   40G   60G  40% /var/ton-work\n"
    )
    monkeypatch.setattr("mytoncore.telemetry.subprocess.run", _fake_df(df_output))
    assert get_validator_disk_name("/var/ton-work") == "/dev/sda1"


@pytest.mark.parametrize(
    "output",
    [
        b"",  # no output at all
        b"Filesystem      Size  Used Avail Use% Mounted on\n",  # header only, no data row
    ],
)
def test_get_validator_disk_name_returns_empty_on_short_output(monkeypatch, output):
    monkeypatch.setattr("mytoncore.telemetry.subprocess.run", _fake_df(output))
    assert get_validator_disk_name("/var/ton-work") == ""


def test_get_db_stats_parses_existing_files(tmp_path):
    (tmp_path / "db_stats.txt").write_text(
        "rocksdb.block.cache.miss COUNT : 100\n"
        "rocksdb.block.cache.hit COUNT : 0\n"  # zero values are dropped
        "rocksdb.db.get.micros P50 : 1.5 P95 : 3.0 COUNT : 10\n"
    )
    (tmp_path / "celldb").mkdir()
    (tmp_path / "celldb" / "db_stats.txt").write_text("celldb.get.count COUNT : 42\n")

    result = get_db_stats(tmp_path)

    assert result["rocksdb"]["ok"] is True
    assert result["rocksdb"]["data"] == {
        "rocksdb.block.cache.miss": 100.0,
        "rocksdb.db.get.micros": {"P50": 1.5, "P95": 3.0, "COUNT": 10.0},
    }
    assert result["celldb"]["ok"] is True
    assert result["celldb"]["data"] == {"celldb.get.count": 42.0}


def test_get_db_stats_reports_missing_files(tmp_path):
    result = get_db_stats(tmp_path)  # empty dir, no stats files

    assert result["rocksdb"]["ok"] is False
    assert result["rocksdb"]["message"] == "db stats file is not exists"
    assert result["celldb"]["ok"] is False
    assert result["celldb"]["message"] == "db stats file is not exists"


@pytest.fixture()
def payload_ton(ton, monkeypatch, tmp_path):
    paths = SimpleNamespace(
        ton_db=tmp_path / "db", ton_work=tmp_path, ton_bin=tmp_path / "bin", mtc_src=tmp_path / "mytonctrl"
    )
    monkeypatch.setattr(type(ton), "get_paths", lambda self: paths)
    monkeypatch.setattr(type(ton), "GetAdnlAddr", lambda self: "ADNL")
    monkeypatch.setattr(type(ton), "GetValidatorStatus", lambda self: {})
    monkeypatch.setattr(type(ton), "GetDbUsage", lambda self: 1)
    monkeypatch.setattr(type(ton), "GetValidatorConfig", lambda self: SimpleNamespace(fullnode="FULLNODE"))
    monkeypatch.setattr(telemetry, "get_pings_values", lambda: {})
    monkeypatch.setattr(telemetry, "get_cpu_name", lambda: "cpu")
    monkeypatch.setattr(telemetry, "get_node_args", lambda: {"--threads": ["4"]})
    monkeypatch.setattr(telemetry, "get_load_avg", lambda: [0.0, 0.0, 0.0])
    return ton


def test_payload_without_systemctl_and_git_checkout(no_systemctl, payload_ton, local, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise AssertionError("git must not be called")

    monkeypatch.setattr(telemetry, "fix_git_config", fail)
    monkeypatch.setattr(telemetry, "get_git_hash", fail)

    payload = build_telemetry_payload(local, payload_ton)

    assert payload["vprocess"] is None
    assert payload["nodeArgs"] is None
    assert payload["gitHashes"] == {"mytonctrl": None, "validator": None}
    assert payload["fullnode_adnl"] == "FULLNODE"
    assert "error" not in caplog.text.lower()


def test_payload_on_a_systemd_host(payload_ton, local, monkeypatch):
    mtc_src = payload_ton.get_paths().mtc_src
    mtc_src.mkdir()
    fixed = []
    monkeypatch.setattr(telemetry, "fix_git_config", fixed.append)
    monkeypatch.setattr(telemetry, "get_git_hash", lambda path: f"hash of {path}")
    monkeypatch.setattr(telemetry, "get_validator_process_info", lambda: {"cpuPercent": 1})

    payload = build_telemetry_payload(local, payload_ton)

    assert payload["vprocess"] == {"cpuPercent": 1}
    assert payload["nodeArgs"] == {"--threads": ["4"]}
    assert payload["gitHashes"]["mytonctrl"] == f"hash of {mtc_src}"
    assert fixed == [mtc_src]
