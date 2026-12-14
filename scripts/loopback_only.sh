#!/usr/bin/env bash
set -euo pipefail

# Keep the hosted runner online while test subprocesses have only private loopback.
exec sudo unshare --net -- /bin/bash -euc '
  ip link set lo up
  path=$1 home=$2 cache=$3 python=$4
  shift 4
  exec runuser -u "$SUDO_USER" -- env -i \
    PATH="$path" HOME="$home" CI=true UV_OFFLINE=1 \
    UV_CACHE_DIR="$cache" UV_PYTHON="$python" "$@"
' loopback-only "$PATH" "$HOME" "${UV_CACHE_DIR:-$HOME/.cache/uv}" "${UV_PYTHON:-3.13}" "$@"
