ARG TON_IMAGE=ghcr.io/ton-blockchain/ton:latest
FROM ${TON_IMAGE}

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3-venv iproute2 iputils-ping \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --home-dir /var/ton-work --no-create-home validator

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

RUN commit=$(validator-engine -V | grep -oE '[0-9a-f]{40}') \
    && mkdir -p /usr/src/ton \
    && curl -fsSL "https://github.com/ton-blockchain/ton/archive/$commit.tar.gz" \
    | tar -xz -C /usr/src/ton --strip-components=1 --wildcards \
        '*/test/tontester/*' '*/tl/generate/scheme/*' '*/crypto/block/block.tlb'

RUN printf '#!/bin/sh\nexec python -m mytonctrl "$@"\n' > /usr/bin/mytonctrl \
    && chmod +x /usr/bin/mytonctrl

ARG VERSION=unknown
ARG COMMIT=unknown
RUN --mount=type=bind,target=/src,rw \
    printf '__version__ = "%s"\n__commit__ = "%s"\n' "$VERSION" "$COMMIT" > /src/mytonctrl/_version.py \
    && python3 -m venv /opt/mytonctrl \
    && /opt/mytonctrl/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/mytonctrl/bin/pip install --no-cache-dir /src

COPY --chmod=755 docker/entrypoint.sh /entrypoint.sh

ENV PATH=/opt/mytonctrl/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /var/ton-work
ENTRYPOINT ["/entrypoint.sh"]
