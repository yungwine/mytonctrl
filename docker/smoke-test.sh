#!/bin/bash
set -euo pipefail

export MYTONCTRL_TAG=${1:?usage: smoke-test.sh <tag of a local ghcr.io/ton-blockchain/mytonctrl image>}
dir=$(mktemp -d)
mkdir "$dir/data"
cp "$(dirname "$0")/compose.yaml" "$dir"
sed -e 's|^PUBLIC_IP=.*|PUBLIC_IP=203.0.113.10|' \
    -e "s|^MYTONCTRL_TAG=.*|MYTONCTRL_TAG=$MYTONCTRL_TAG|" \
    -e 's|^GLOBAL_CONFIG_URL=.*|GLOBAL_CONFIG_URL=https://ton-blockchain.github.io/testnet-global.config.json|' \
    -e 's|^TELEMETRY=.*|TELEMETRY=false|' \
    -e 's|^THREADS=.*|THREADS=2|' \
    "$(dirname "$0")/.env.example" > "$dir/.env"
cd "$dir"

cleanup() {
    status=$?
    if [ $status -ne 0 ]; then
        docker compose logs --tail 50
    fi
    docker compose down
    docker run --rm -v "$dir:/smoke" --entrypoint rm "ghcr.io/ton-blockchain/mytonctrl:$MYTONCTRL_TAG" -rf /smoke/data
    rm -rf "$dir"
    exit $status
}
trap cleanup EXIT

wait_for_log() {
    for _ in $(seq 60); do
        if grep -q "$1" <<< "$(docker compose logs mytonctrl)"; then
            return
        fi
        sleep 1
    done
    echo "no '$1' in the mytonctrl log" >&2
    return 1
}

check() {
    local output
    output=$(docker compose exec -T mytonctrl mytonctrl --cmd "$1")
    echo "$output"
    grep -q "$2" <<< "$output"
}

docker compose up -d
wait_for_log 'attached to the node'
check status 'Local validator wallet address'
check 'enable_mode nominator-pool' 'enable_mode - '
check 'new_pool smoke 40 5 10000 10000' 'NewPool - '
check create_backup 'create_backup - '
docker compose exec -T mytonctrl sh -c 'tar -tzf mytonctrl_backup_*.tar.gz' | grep -F validator_wallet_001.pk

check benchmark 'docker compose stop node'
docker compose stop node
check 'benchmark --duration 15 --shards 1 --spammers 1 --tps 100' 'Benchmark Summary'

docker compose restart
wait_for_log 'already attached to the node'
check status 'Public ADNL address of node'
echo "smoke test passed"
