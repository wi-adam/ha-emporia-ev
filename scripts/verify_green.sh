#!/bin/sh
# Pin the official Green 2026.12.4 arm64 manifest. No real HA config or credentials.
set -eu
cd "$(dirname "$0")/.."
image='ghcr.io/home-assistant/green-homeassistant@sha256:6b6d7b643e4fc594953151927b0ae740751690c078ca0fd15e1fdfe159a537bf'
docker run -i --rm --platform linux/arm64 --network none --cap-drop ALL \
    --security-opt no-new-privileges --read-only --user 65534:65534 \
    --tmpfs /tmp:rw,nosuid,size=256m --workdir /review \
    --mount "type=bind,src=$PWD/custom_components,dst=/review/custom_components,readonly" \
    --entrypoint python3 "$image" -IB - < scripts/verify_green.py
