from __future__ import annotations

import os
import stat

import pytest

from mytoncore import background_runner
from mytoncore.background_runner import BackgroundRunner


@pytest.fixture(autouse=True)
def old_dir(tmp_path, monkeypatch):
    path = tmp_path / "old_tmp"
    monkeypatch.setattr(background_runner, "OLD_TEMP_DIR", str(path))
    return path


@pytest.fixture()
def runner(ton) -> BackgroundRunner:
    return BackgroundRunner(ton.local)


def test_no_old_dir(runner, ton):
    runner._move_old_temp_dir()
    assert os.listdir(ton.tempDir) == []


def test_files_and_backups_are_moved(runner, ton, old_dir):
    (old_dir / "auto_backups").mkdir(parents=True)
    (old_dir / "auto_backups" / "backup.zip").write_text("keys")
    (old_dir / "1_ElectionEntry.json").write_text("{}")

    runner._move_old_temp_dir()

    assert not old_dir.exists()
    assert sorted(os.listdir(ton.tempDir)) == ["1_ElectionEntry.json", "auto_backups"]
    with open(ton.tempDir + "auto_backups/backup.zip") as file:
        assert file.read() == "keys"


def test_what_cannot_be_moved_is_closed(runner, ton, old_dir):
    old_dir.mkdir(mode=0o755)
    (old_dir / "a").write_text("old")
    (old_dir / "b").write_text("old")
    with open(ton.tempDir + "a", "w") as file:
        file.write("new")

    with pytest.raises(OSError):
        runner._move_old_temp_dir()

    assert stat.S_IMODE(old_dir.stat().st_mode) == 0o700
    assert os.listdir(old_dir) == ["a"]
    with open(ton.tempDir + "a") as file:
        assert file.read() == "new"


def test_dir_of_another_user_is_not_trusted(runner, ton, old_dir, monkeypatch):
    old_dir.mkdir()
    (old_dir / "1_ElectionEntry.json").write_text("{}")
    uid = os.geteuid()
    monkeypatch.setattr(background_runner.os, "geteuid", lambda: uid + 1)

    runner._move_old_temp_dir()

    assert os.listdir(old_dir) == ["1_ElectionEntry.json"]
    assert os.listdir(ton.tempDir) == []


def test_symlink_is_not_followed(runner, ton, old_dir, tmp_path):
    target = tmp_path / "target"
    target.mkdir(mode=0o755)
    (target / "file").write_text("x")
    old_dir.symlink_to(target)

    runner._move_old_temp_dir()

    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    assert os.listdir(target) == ["file"]
    assert os.listdir(ton.tempDir) == []
