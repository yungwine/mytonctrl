from __future__ import annotations

import argparse
import shutil
import time
from contextlib import suppress
from pathlib import Path

from mypylib.logger import setup_logging
from mypylib.mypylib import Dict, MyPyClass
from mytoncore.events import enable_vc_event
from mytoncore.models import Paths
from mytoncore.mytoncore import MyTonCore

NODE_KEY_FILES = ("client", "server.pub", "liteserver.pub")
RETRY_INTERVAL = 3


def find_program(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise Exception(f"{name} is not found in PATH")
    return path


def wait_for_node(local: MyPyClass, ton: MyTonCore, node_keys_dir: Path, keys_dir: Path) -> None:
    while True:
        try:
            for name in NODE_KEY_FILES:
                with suppress(shutil.SameFileError):
                    shutil.copy(node_keys_dir / name, keys_dir / name)
            ton.GetValidatorConfig()
            return
        except Exception as e:
            local.add_log(f"waiting for the node: {e}", "info")
            time.sleep(RETRY_INTERVAL)


def attach(
    local: MyPyClass,
    node_keys_dir: Path,
    global_config: Path,
    fift_libs_dir: Path,
    smartcont_dir: Path,
    node_host: str,
    console_port: int,
    liteserver_port: int,
    telemetry: bool,
) -> None:
    if local.db.adnlAddr is not None:
        local.add_log("already attached to the node", "info")
        return
    keys_dir = Paths().ton_keys

    local.db.config.logLevel = "debug"
    local.db.config.isLocaldbSaving = True
    local.db.paths = Dict(global_config=str(global_config))
    local.db.fift = Dict(
        appPath=find_program("fift"),
        libsPath=str(fift_libs_dir),
        smartcontsPath=str(smartcont_dir),
    )
    local.db.liteClient = Dict(
        appPath=find_program("lite-client"),
        configPath=str(global_config),
        liteServer=Dict(ip=node_host, port=liteserver_port, pubkeyPath=str(keys_dir / "liteserver.pub")),
    )
    local.db.validatorConsole = Dict(
        appPath=find_program("validator-engine-console"),
        privKeyPath=str(keys_dir / "client"),
        pubKeyPath=str(keys_dir / "server.pub"),
        addr=f"{node_host}:{console_port}",
    )
    local.db.sendTelemetry = telemetry
    local.db.initialSync = True
    local.save()

    keys_dir.mkdir(parents=True, exist_ok=True)
    wait_for_node(local, MyTonCore(local), node_keys_dir, keys_dir)
    enable_vc_event(local, "enableVC")
    local.add_log("attached to the node", "info")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="mytoninstaller.attach",
        description="Set up MyTonCtrl for a TON node that is already configured, e.g. by the official TON docker image",
        allow_abbrev=False,
    )
    parser.add_argument("--node-keys-dir", type=Path, required=True, help="directory with the node's client, server.pub and liteserver.pub")
    parser.add_argument("--global-config", type=Path, required=True, help="global config of the network")
    parser.add_argument("--fift-libs-dir", type=Path, required=True, help="directory with Fift.fif and other fift libraries")
    parser.add_argument("--smartcont-dir", type=Path, required=True, help="directory with wallet-v3.fif and other TON scripts")
    parser.add_argument("--node-host", default="127.0.0.1", help="address of the node (default: 127.0.0.1)")
    parser.add_argument("--console-port", type=int, required=True, help="validator console port of the node")
    parser.add_argument("--liteserver-port", type=int, required=True, help="liteserver port of the node")
    parser.add_argument("--no-telemetry", action="store_true", help="do not send telemetry")
    return parser.parse_args(argv)


def _main() -> None:
    args = _parse_args()
    setup_logging("debug")
    attach(
        MyPyClass("mytoncore.py"),
        args.node_keys_dir,
        args.global_config,
        args.fift_libs_dir,
        args.smartcont_dir,
        args.node_host,
        args.console_port,
        args.liteserver_port,
        not args.no_telemetry,
    )


if __name__ == "__main__":
    _main()
