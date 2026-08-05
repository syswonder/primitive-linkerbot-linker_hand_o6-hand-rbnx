#!/usr/bin/env bash
# Start the LinkerHand O6 dexterous-hand primitive.
#
# Runs on a Python env holding python-can + numpy AND robonix_api / grpcio
# (see README.md). The LinkerHand SDK itself is vendored into this package.
#
# NOTE: the primitive brings the CAN interface up at init (`ip link set …`). If
# this process is not root, export PREFLIGHT_SUDO_PASS so the `sudo -S` works,
# or bring can0 up beforehand:
#   sudo ip link set can0 up type can bitrate 1000000
set -euo pipefail
echo "[o6_hand] starting..."

PKG_ROOT="${RBNX_PACKAGE_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "$PKG_ROOT"

# Python env with python-can + numpy + the robonix deps (override
# LINKERHAND_O6_PYTHON to point elsewhere).
PYTHON="${LINKERHAND_O6_PYTHON:-$HOME/miniconda3/envs/bb_d1_robonix/bin/python3}"

# robonix_api ships as a source dir; the Primitive constructor then adds
# rbnx-build/codegen/{proto_gen,robonix_mcp_types} to sys.path itself.
ROBONIX_API="$(rbnx path robonix-api)"
export PYTHONPATH="${ROBONIX_API}:${PKG_ROOT}:${PYTHONPATH:-}"

exec "$PYTHON" -m linkerhand_o6.main
