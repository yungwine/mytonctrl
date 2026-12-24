# MyTonCtrl in Docker

`compose.yaml` starts two containers:

- `node` - the official [TON image](https://github.com/ton-blockchain/ton/pkgs/container/ton), unchanged
- `mytonctrl` - MyTonCtrl, which connects to that node on the first start

The setup is new: try it on testnet before using it for a mainnet validator.

## Requirements

- Linux host with Docker Engine and the Docker Compose plugin
- [hardware for a TON node](https://docs.ton.org/v3/guidelines/nodes/overview)
- fast NVMe disk for `DATA_DIR`. The default `./data` is next to `compose.yaml`, which is often on a slower system disk
- public IPv4 address with UDP ports `VALIDATOR_PORT` and `QUIC_PORT` open

The containers use the host network. Close TCP port `CONSOLE_PORT` in the firewall, and `LITE_PORT` too unless the liteserver should be public.

## Start

```shell
mkdir mytonctrl && cd mytonctrl
wget https://raw.githubusercontent.com/ton-blockchain/mytonctrl/master/docker/compose.yaml
wget -O .env https://raw.githubusercontent.com/ton-blockchain/mytonctrl/master/docker/.env.example
```

Set `PUBLIC_IP` in `.env` and check the other settings there.

To avoid a sync that takes days, also set `DUMP_URL`. On the first start the node downloads the database and unpacks it on the fly, which takes an hour or more; `docker compose logs -f node` shows the progress. In December 2026 the database takes about 390 GB in mainnet and 640 GB in testnet.

Then run:

```shell
docker compose up -d
```

On the first start MyTonCtrl waits for the node, copies its keys, and creates the wallet `validator_wallet_001` and an ADNL address.

## Use

```shell
docker compose exec mytonctrl mytonctrl               # open the console
docker compose exec mytonctrl mytonctrl --cmd status  # run one command
docker compose logs -f mytonctrl                      # or node
```

`validator` mode is enabled by default. To run a liteserver only, use `disable_mode validator` and then `enable_mode liteserver` in the console.

## Update

```shell
docker compose pull
docker compose up -d
```

`TON_TAG` and `MYTONCTRL_TAG` in `.env` select the versions.

## Change node settings

Edit the node arguments in `.env` and run `docker compose up -d`. `PUBLIC_IP`, the ports and `TELEMETRY` are used on the first start only.

## Data and backups

Everything is stored in `DATA_DIR` (`./data` by default):

| Path | Content |
|------|---------|
| `db` | node database, configuration and keys |
| `keys` | MyTonCtrl's copy of the keys for the node |
| `mytoncore` | MyTonCtrl settings and **wallet private keys** |

Archives made by `create_backup` appear in `DATA_DIR`. Copy them to another machine: they contain the wallet keys. If you enable `auto_backup`, also run `set auto_backup_path /var/ton-work/auto_backups`, otherwise these backups are lost with the container.

## Run the node and MyTonCtrl on different hosts

Both hosts use the same `compose.yaml` and `.env`, except for two settings:

| Setting | Node host | MyTonCtrl host |
|---------|-----------|----------------|
| `COMPOSE_PROFILES` | `node` | `mytonctrl` |
| `NODE_HOST` | not used | address of the node host |

1. Start the node. On the first start it creates its keys in `DATA_DIR/db`.
2. Copy four files to the same place on the MyTonCtrl host, for example:

   ```shell
   mkdir -p data/db
   ssh <node host> 'sudo tar -C <DATA_DIR>/db -c client server.pub liteserver.pub ton-global.config' | sudo tar -C data/db -x
   ```

3. Start MyTonCtrl.

- `client` is a private key that gives full control over the node, keep it secret.
- Open TCP ports `CONSOLE_PORT` and `LITE_PORT` of the node host for the MyTonCtrl host only.
- `status` and telemetry show the CPU, memory, disk and database size of the MyTonCtrl host, not of the node.

## Kubernetes

[kubernetes.yaml](kubernetes.yaml) runs the node and MyTonCtrl in one pod. Set `PUBLIC_IP`, the storage and the image versions there, then:

```shell
kubectl apply -f kubernetes.yaml
kubectl exec -it ton-0 -c mytonctrl -- mytonctrl
```

The containers take the same variables as in `.env.example`, for example `DUMP_URL` and `THREADS` for the node.

- Keep `enableServiceLinks: false`. Otherwise a service named `validator`, `quic`, `console` or `lite` sets variables such as `VALIDATOR_PORT` to wrong values.
- Keep `shareProcessNamespace: true`. Otherwise the node ignores the stop signal and is killed after the grace period.
- `PUBLIC_IP` is used on the first start only, so the pod must stay on the same machine.
- Both containers run as uid 1000. MyTonCtrl then keeps its settings and wallets in `.local/share/mytoncore` on the volume.
- Changing either image recreates the pod and restarts the node. To update MyTonCtrl alone, run it in a separate pod: set `NODE_HOST` to the service of the node, open TCP ports 30002 and 30003 in that service, and mount a secret with the four files [listed above](#run-the-node-and-mytonctrl-on-different-hosts) at `/var/ton-work/db`.

## Attach to an existing node

The `mytonctrl` container can also manage a node that already runs on the host without Docker, for example one set up by a regular MyTonCtrl installation. Use this `compose.yaml` instead:

```yaml
services:
  mytonctrl:
    image: ghcr.io/ton-blockchain/mytonctrl:latest
    init: true
    network_mode: host
    restart: unless-stopped
    environment:
      TELEMETRY: "true"
    command:
      - --node-keys-dir=/node-keys
      - --global-config=/global.config.json
      - --console-port=<validator console port>
      - --liteserver-port=<liteserver port>
    volumes:
      - ./data:/var/ton-work
      - ./data/mytoncore:/usr/local/bin/mytoncore
      - /var/ton-work/db:/var/ton-work/db:ro
      - /var/ton-work/keys:/node-keys:ro
      - /usr/bin/ton/global.config.json:/global.config.json:ro
```

A regular installation keeps both ports in `mytoncore.db`: `validatorConsole.addr` and `liteClient.liteServer.port`.

- Run only one MyTonCtrl per node and stop the old one first: `sudo systemctl disable --now mytoncore`. Two of them delete each other's custom overlays.
- This does not move a working validator: the container does not take over the old settings, wallets and stakes. It creates its own wallet and adds a new ADNL address to the node.

## Differences from a regular installation

These commands do not work in the container:

| Command | Use instead |
|---------|-------------|
| `update`, `upgrade` | `docker compose pull` and `docker compose up -d` |
| `installer set_node_argument` | `.env` |
| `reload_global_config` | `docker compose restart node` |
| `installer clcf` | `installer clcf <path>` |
| `installer enable` | not available |
| `restore_backup` | not available |

## Benchmark

Stop the node first, `benchmark` refuses to run next to it:

```shell
docker compose stop node
docker compose exec mytonctrl mytonctrl --cmd benchmark
docker compose start node
```

It needs about 84 GB of free space in `DATA_DIR` and takes 11 minutes with the default settings. The first run downloads Python and libraries. For a short check use `--cmd "benchmark --duration 60 --shards 1"`.

## Build and test the image

Run from the repository root:

```shell
docker build -t ghcr.io/ton-blockchain/mytonctrl:smoke -f docker/Dockerfile .
docker/smoke-test.sh smoke
```
