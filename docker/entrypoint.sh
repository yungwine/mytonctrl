#!/bin/sh
set -e

if [ "$TELEMETRY" = "false" ]; then
    set -- "$@" --no-telemetry
fi

python -m mytoninstaller.attach \
    --node-keys-dir /var/ton-work/db \
    --global-config /var/ton-work/db/ton-global.config \
    --fift-libs-dir /usr/lib/fift \
    --smartcont-dir /usr/share/ton/smartcont \
    --node-host "${NODE_HOST:-127.0.0.1}" \
    --console-port "${CONSOLE_PORT:-30002}" \
    --liteserver-port "${LITE_PORT:-30003}" \
    "$@"

exec python -m mytoncore
