#!/usr/bin/env bash
# SPDX-License-Identifier: MulanPSL-2.0
# Start the LinkerHand O6 dexterous-hand primitive.
#
# Runs from the self-contained venv created by scripts/build.sh
# (rbnx-build/venv). Override with LINKERHAND_O6_PYTHON to use another env.
#
# NOTE: the primitive brings the CAN interface up at init (`ip link set …`). If
# this process is not root, export PREFLIGHT_SUDO_PASS so the `sudo -S` works,
# or bring can0 up beforehand:
#   sudo ip link set can0 up type can bitrate 1000000
set -euo pipefail
echo "[o6_hand] starting..."

PKG_ROOT="${RBNX_PACKAGE_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "$PKG_ROOT"

PY="$PKG_ROOT/rbnx-build/venv/bin/python"
if [[ ! -x "$PY" ]]; then
    PY="${LINKERHAND_O6_PYTHON:-$(command -v python3)}"
fi

# robonix_api ships as a source dir; the Primitive constructor then adds
# rbnx-build/codegen/{proto_gen,robonix_mcp_types} to sys.path itself.
ROBONIX_API="$(rbnx path robonix-api)"
export PYTHONPATH="${ROBONIX_API}:${PKG_ROOT}:${PYTHONPATH:-}"

exec "$PY" -m linkerhand_o6.main
