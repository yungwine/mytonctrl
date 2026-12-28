from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from mytoncore.utils import get_package_resource_path
from tests.helpers import has_gnu

pytestmark = pytest.mark.skipif(not has_gnu("cp") or not has_gnu("xargs"), reason="the scripts need GNU cp and xargs")

STUBS = {
    "id": "echo 0",
    "systemctl": "",
    "apt-get": "",
    "wget": "",
    # `git clone url` makes ./mytonctrl, `git clone --recursive url .` fills the current dir
    "git": '''
if [ "$1" = clone ]; then
    ls -ld "$TMPDIR"/* | cut -c1-10 >> "$LOG"
    for last; do :; done
    [ "$last" = . ] || { mkdir mytonctrl; cd mytonctrl; }
    echo new > code
fi''',
    "cmake": "echo built > validator-engine",
    "ninja": "",
    "pip_python": 'echo "pip in $PWD: $*" >> "$LOG"',
}


@pytest.fixture()
def run(tmp_path):
    bin_dir, tmp, log = tmp_path / "bin", tmp_path / "tmp", tmp_path / "log"
    bin_dir.mkdir()
    tmp.mkdir()
    for name, body in STUBS.items():
        (bin_dir / name).write_text(f"#!/bin/bash\n{body}\n")
        (bin_dir / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "TMPDIR": str(tmp), "LOG": str(log)}

    def _run(script: str, *args: str) -> list[str]:
        with get_package_resource_path("mytonctrl", f"scripts/{script}") as path:
            text = path.read_text()
        for system_dir in ("/usr/bin/", "/etc/systemd/system/"):
            text = text.replace(system_dir, f"{tmp_path}{system_dir}")
        script_path = tmp_path / script
        script_path.write_text(text)
        process = subprocess.run(
            ["bash", str(script_path), *args], env=env, cwd=tmp_path,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        assert process.returncode == 0, process.stdout
        assert os.listdir(tmp) == []
        return log.read_text().splitlines()

    return _run


def test_update_uses_a_private_dir(run, tmp_path):
    src: Path = tmp_path / "src"
    src.mkdir()
    (src / "old").write_text("old")

    log = run("update.sh", "-S", str(src), "-p", "pip_python")

    assert log[0] == "drwx------"
    assert log[-1] == f"pip in {src}: -m pip install -U ."
    assert os.listdir(src) == ["code"]


def test_upgrade_uses_a_private_dir(run, tmp_path):
    src, bin_dir = tmp_path / "src", tmp_path / "ton-bin"
    bin_dir.mkdir()
    (bin_dir / "global.config.json").write_text("{}")
    (bin_dir / "validator-engine").write_text("old")

    log = run("upgrade.sh", "-S", str(src), "-B", str(bin_dir))

    assert log == ["drwx------"]
    assert (src / "code").read_text() == "new\n"
    assert (bin_dir / "validator-engine").read_text() == "built\n"
    assert (bin_dir / "global.config.json").exists()
    assert (bin_dir / "validator-engine").stat().st_mode & 0o044 == 0o044
