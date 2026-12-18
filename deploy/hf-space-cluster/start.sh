#!/bin/sh
# Start Tailscale (userspace), the free LLM gateway, then the web app with the cluster.
set -eu
SOCK=/tmp/tailscaled.sock

if [ -n "${TS_AUTHKEY:-}" ]; then
  # userspace networking: inbound tailnet connections are forwarded to 127.0.0.1, so the
  # orchestrator (127.0.0.1:8700) and gateway (127.0.0.1:8800) are reachable from the
  # tailnet only. Outbound to the tailnet goes through the local proxy on :1055.
  tailscaled --tun=userspace-networking --state=mem: --socket="$SOCK" \
    --socks5-server=localhost:1055 --outbound-http-proxy-listen=localhost:1055 &
  for i in $(seq 1 30); do [ -S "$SOCK" ] && break; sleep 1; done
  tailscale --socket="$SOCK" up --authkey="$TS_AUTHKEY" \
    --hostname="${TS_HOSTNAME:-alzgraph-cloud}" --accept-dns=false
  export TAILNET_PROXY="http://localhost:1055"
else
  echo "TS_AUTHKEY is not set: the Space does not join the tailnet, so no laptop can" \
       "reach the orchestrator; collections run on the Space only." >&2
fi

# Claude Code reads CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`, your subscription).
# Make sure no billed API key is ever picked up.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN || true

# The free LLM gateway, unless the app is pointed at another LLM endpoint.
if [ -z "${LLM_BASE_URL:-}" ]; then
  : "${GATEWAY_TOKEN:=$(python -c 'import secrets; print(secrets.token_hex(16))')}"
  export GATEWAY_TOKEN
  python -m alzgraph.cluster gateway --host 127.0.0.1 --port 8800 &
  export LLM_BASE_URL="http://127.0.0.1:8800/v1" LLM_API_KEY="$GATEWAY_TOKEN"
  export LLM_MODEL="${LLM_MODEL:-auto}" LLM_TIMEOUT_S="${LLM_TIMEOUT_S:-240}"
fi

exec python -m alzgraph.api
