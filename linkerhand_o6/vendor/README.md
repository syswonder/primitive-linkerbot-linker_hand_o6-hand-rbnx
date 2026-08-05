# Vendored LinkerHand O6 CAN backend

Upstream: <https://github.com/linker-bot/linkerhand-python-sdk> (SDK 3.1.1)
Pinned commit: see [`UPSTREAM_COMMIT`](UPSTREAM_COMMIT)

The official SDK is not distributed on PyPI and is not importable as an ordinary
package: `LinkerHand/linker_hand_api.py` appends its own directory to
`sys.path`, then `from utils.open_can import OpenCan` and friends resolve only
relative to that root. It also reads `LinkerHand/config/setting.yaml` for the
hand model, CAN channel, and a **plaintext sudo password** used to raise the CAN
interface.

None of that fits a robonix primitive, whose configuration arrives from
`robonix_manifest.yaml` through the `driver` lifecycle contract. So the two
files the O6 CAN path actually needs are vendored here instead of importing the
SDK wholesale.

## What is here

| File | Origin | Modified? |
| --- | --- | --- |
| `linker_hand_o6_can.py` | `LinkerHand/core/can/linker_hand_o6_can.py` | Yes — the two SDK-internal imports rewritten to package-relative. Nothing else. |
| `color_msg.py` | `LinkerHand/utils/color_msg.py` | No |
| `can_iface.py` | replaces `LinkerHand/utils/open_can.py` | Rewritten (see below) |

`can_iface.py` keeps the `OpenCan` call surface the vendored backend expects
(`open_can` / `close_can` / `is_can_up_sysfs`) but takes the sudo password from
the `PREFLIGHT_SUDO_PASS` env var rather than a committed yaml, and raises on
bring-up failure instead of swallowing every exception, so a dead bus surfaces
as a failed `driver` init rather than as silently dropped frames.

The rest of the SDK — the other hand models, the RS485 backends, the touch
matrix helpers, the arc/range mapping tables, the Qt GUI — is not needed and is
not copied.

## Why not `pip install` or a submodule

Discussed and decided: vendoring keeps the package self-contained (a
`rbnx clean --cache` followed by `rbnx build` needs no network access to the
SDK), and the surface in use is small and stable. The cost is that upstream
fixes have to be pulled in by hand.

## Refreshing against upstream

```bash
git clone https://github.com/linker-bot/linkerhand-python-sdk /tmp/lh_sdk
cp /tmp/lh_sdk/LinkerHand/core/can/linker_hand_o6_can.py linkerhand_o6/vendor/
cp /tmp/lh_sdk/LinkerHand/utils/color_msg.py               linkerhand_o6/vendor/
git -C /tmp/lh_sdk rev-parse HEAD > linkerhand_o6/vendor/UPSTREAM_COMMIT
```

Then re-apply the import rewrite at the top of `linker_hand_o6_can.py` (the
comment there marks it), and re-check two things the primitive depends on:

- `get_finger_order()` still returns the six axis names in hardware order.
- `get_current_status()` still returns raw 0–255 values with 255 = open.
