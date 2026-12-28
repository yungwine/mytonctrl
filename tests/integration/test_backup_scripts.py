from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path

import pytest

from mytoncore.utils import get_package_resource_path
from mytonctrl.utils import get_current_user
from tests.helpers import has_gnu


class Host:
    """A node and a mytoncore dir under tmp_path; services and chown are stubbed."""

    def __init__(self, root: Path):
        self.root = root
        self.ton = root / "ton-work"
        self.mtc = root / "share" / "mytoncore"
        self.tmp = root / "tmp"
        self.bin = root / "bin"
        for path in (self.ton / "db" / "keyring", self.ton / "keys", self.mtc / "wallets", self.tmp, self.bin):
            path.mkdir(parents=True)
        for name in ("systemctl", "chown"):
            (self.bin / name).write_text("#!/bin/sh\n")
            (self.bin / name).chmod(0o755)

    def fill(self) -> None:
        self.write(self.ton / "db" / "config.json", json.dumps({"addrs": [{"ip": 1}]}))
        self.write(self.ton / "db" / "keyring" / "AABB", "node key", 0o600)
        self.write(self.ton / "keys" / "client", "console key", 0o600)
        self.write(self.mtc / "mytoncore.db", "{}")
        self.write(self.mtc / "wallets" / "w.pk", "wallet key", 0o600)
        self.write(self.mtc / "venv" / "bin" / "python", "")
        self.write(self.mtc / "tmp" / "auto_backups" / "old.zip", "old backup")
        self.mtc.chmod(0o755)  # as in the archives of old versions
        (self.ton / "keys").chmod(0o755)

    @staticmethod
    def write(path: Path, text: str, mode: int = 0o644) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(mode)

    def run(self, script: str, *args: str) -> subprocess.CompletedProcess:
        env = {
            **os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "TMPDIR": str(self.tmp),
            "COPYFILE_DISABLE": "1",  # no ._* files in archives on macOS
        }
        with get_package_resource_path("mytonctrl", f"scripts/{script}") as path:
            return subprocess.run(
                ["bash", str(path), "-u", get_current_user(), "-m", str(self.mtc), "-t", str(self.ton), *args],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture()
def donor(tmp_path) -> Host:
    host = Host(tmp_path / "donor")
    host.fill()
    return host


@pytest.fixture()
def archive(donor) -> Path:
    path = donor.root / "backup.tar.gz"
    process = donor.run("create_backup.sh", "-k", str(donor.ton / "keys"), "-d", str(path))
    assert process.returncode == 0, process.stdout
    return path


def test_archive_is_private_and_complete(donor, archive):
    assert _mode(archive) == 0o600
    with tarfile.open(archive) as tar:
        files = sorted(item.name for item in tar.getmembers() if item.isfile())
        keys_dir = tar.getmember("./keys")
    assert files == [
        "./db/collators-list.json", "./db/config.json", "./db/keyring/AABB",
        "./keys/client", "./mytoncore/mytoncore.db", "./mytoncore/wallets/w.pk",
    ]
    assert keys_dir.mode & 0o055 == 0o055
    assert os.listdir(donor.tmp) == []


def test_failed_backup_leaves_no_copies(donor):
    shutil.rmtree(donor.ton / "db" / "keyring")
    process = donor.run("create_backup.sh", "-k", str(donor.ton / "keys"), "-d", str(donor.root / "b.tar.gz"))
    assert process.returncode == 3
    assert not (donor.root / "b.tar.gz").exists()
    assert os.listdir(donor.tmp) == []


@pytest.mark.skipif(not has_gnu("cp"), reason="restore_backup.sh needs GNU cp")
def test_restore_keeps_node_dirs_open_and_leaves_no_copies(archive, tmp_path):
    host = Host(tmp_path / "recipient")
    process = host.run("restore_backup.sh", "-n", str(archive))
    assert process.returncode == 0, process.stdout

    assert (host.ton / "db" / "keyring" / "AABB").read_text() == "node key"
    assert (host.ton / "keys" / "client").read_text() == "console key"
    assert (host.mtc / "wallets" / "w.pk").read_text() == "wallet key"
    assert _mode(host.ton / "db") & 0o055 == 0o055
    assert _mode(host.ton / "keys") & 0o055 == 0o055
    assert _mode(host.mtc) == 0o700
    assert os.listdir(host.tmp) == []
