#!/usr/bin/env bash
# SPDX-License-Identifier: MulanPSL-2.0
# Build phase: create a self-contained uv venv under rbnx-build/, install the
# primitive runtime + codegen deps, then run rbnx codegen so the hand gRPC
# servicer stubs + message classes (hand_pb2, hand_pb2_grpc) are generated.
#
# The LinkerHand SDK is vendored into this package, so nothing else is fetched
# at build time beyond PyPI wheels.
set -euo pipefail
# Use TUNA mirror for uv/pip when on a domestic (CN) network. Override via env.
: "${UV_INDEX_URL:=https://pypi.tuna.tsinghua.edu.cn/simple}"
: "${PIP_INDEX_URL:=https://pypi.tuna.tsinghua.edu.cn/simple}"
export UV_INDEX_URL PIP_INDEX_URL
PKG="${RBNX_PACKAGE_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "$PKG"

BUILD="rbnx-build"
VENV="$BUILD/venv"

if [[ "${RBNX_BUILD_CLEAN:-}" == "1" ]]; then
    echo "[o6_hand/build] clean: removing $BUILD"
    rm -rf "$BUILD"
fi

if ! command -v uv >/dev/null 2>&1; then
    echo "[o6_hand/build] error: 'uv' not found on PATH. Install: https://docs.astral.sh/uv/" >&2
    exit 1
fi
[[ -d "$VENV" ]] || uv venv "$VENV"

# Install runtime + codegen deps only when the marker is missing (idempotent
# builds; versions mirror pylib/robonix-api/pyproject.toml).
if [[ ! -f "$BUILD/.deps-installed" ]]; then
    echo "[o6_hand/build] uv pip install deps → $VENV"
    uv pip install --python "$VENV/bin/python" \
        "grpcio==1.80.0" \
        "grpcio-tools==1.76.0" \
        "protobuf==6.33.6" \
        "mcp>=1.27,<2" \
        "fastmcp>=3,<5" \
        "pyyaml>=6" \
        "python-can" \
        "numpy" \
        "uvicorn>=0.30"
    touch "$BUILD/.deps-installed"
fi

echo "[o6_hand/build] rbnx codegen"
RBNX_CODEGEN_PYTHON="$PKG/$VENV/bin/python" \
    PATH="$PKG/$VENV/bin:$PATH" \
    rbnx codegen -p "$PKG"

# Verify generated stubs and runtime deps import cleanly so a broken env
# degrades at build time instead of at `rbnx boot`.
ROBONIX_API="$(rbnx path robonix-api)"
PYTHONPATH="$PKG/$BUILD/codegen/proto_gen:$ROBONIX_API:${PYTHONPATH:-}" "$VENV/bin/python" - <<'PY'
import can
import numpy
import robonix_api
import robonix_contracts_pb2
import robonix_contracts_pb2_grpc
from linkerhand_o6 import hand  # noqa: F401
print("[o6_hand/build] runtime + generated gRPC imports OK")
PY

echo "[o6_hand/build] done"
