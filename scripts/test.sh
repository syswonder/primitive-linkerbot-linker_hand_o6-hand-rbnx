#!/usr/bin/env bash
# SPDX-License-Identifier: MulanPSL-2.0
# No-hardware tests for the O6 hand primitive: get_state mapping, fresh-reply
# behaviour and compatibility with the generated global hand contract stubs.
#
# Uses the self-contained venv built by scripts/build.sh when present, else
# LINKERHAND_O6_PYTHON, else python3. Never opens CAN or touches hardware.
set -euo pipefail
PKG="${RBNX_PACKAGE_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "$PKG"

PY="$PKG/rbnx-build/venv/bin/python"
if [[ ! -x "$PY" ]]; then
    PY="${LINKERHAND_O6_PYTHON:-}"
fi
if [[ -z "${PY}" || ! -x "$PY" ]]; then
    PY="$(command -v python3)"
fi

if [[ ! -f "$PKG/rbnx-build/codegen/proto_gen/hand_pb2.py" ]]; then
    echo "[o6_hand/test] generated stubs missing; run bash scripts/build.sh first" >&2
    exit 1
fi

# rbnx codegen path discovery: robonix_api is a source dir, not an installed
# package; the Primitive constructor adds rbnx-build/codegen/{proto_gen,...}.
ROBONIX_API="$(rbnx path robonix-api)"
export PYTHONPATH="${ROBONIX_API}:${PKG}:${PYTHONPATH:-}"

exec "$PY" -m unittest discover -s tests -v
