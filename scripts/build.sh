#!/usr/bin/env bash
# Build phase: run rbnx codegen so the hand gRPC servicer stubs + message
# classes (hand_pb2, hand_pb2_grpc) are generated under rbnx-build/codegen/.
#
# The LinkerHand SDK is vendored (linkerhand_o6/vendor/), so there is nothing to
# fetch here — only python-can and numpy have to be present in the runtime env.
set -euo pipefail
PKG="${RBNX_PACKAGE_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"

# rbnx codegen invokes `python3` from PATH and needs grpcio-tools there. Put
# the runtime env first (see README.md for what it must contain).
ENV_PY="${LINKERHAND_O6_PYTHON:-$HOME/miniconda3/envs/bb_d1_robonix/bin/python3}"
[ -x "$ENV_PY" ] && export PATH="$(dirname "$ENV_PY"):$PATH"

FLAGS=()
[[ "${RBNX_BUILD_CLEAN:-}" == "1" ]] && FLAGS+=(--clean)
rbnx codegen -p "$PKG" "${FLAGS[@]}"
echo "[o6_hand] build done"
