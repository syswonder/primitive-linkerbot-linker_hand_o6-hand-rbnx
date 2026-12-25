> [!IMPORTANT]
> **Archived / Migrated to Monorepo**: This repository has been migrated into [`syswonder/robonix`](https://github.com/syswonder/robonix/tree/dev) (`dev` branch) and is frozen for archival. All future development, bug fixes, and issues are tracked in the monorepo.
>
> - **New location**: [`primitives/hand/linker_o6/`](https://github.com/syswonder/robonix/tree/dev/primitives/hand/linker_o6/)
> - **Merged PR(s)**: [#476](https://github.com/syswonder/robonix/pull/476) (`134b2a8656`)
> - **Last standalone version**: `main` @ `4afe5863d0`
> - **Notes**: Unified with the RS-485/JAKA LinkerHand O6 driver into a single shared primitive (`primitives/hand/linker_o6/`).
>
> **How to switch**:
> 1. Clone or pull `syswonder/robonix` (`dev` branch) and export `ROBONIX_SOURCE_PATH="$(pwd -P)"`.
> 2. In your `robonix_manifest.yaml`, replace the `url`/`branch` entry for this repository with `path: ${ROBONIX_SOURCE_PATH}/primitives/hand/linker_o6`.

# primitive-linkerbot-linker_hand_o6-hand-rbnx

*[中文版](./README_CN.md)*

`robonix.primitive.linkerbot.linker_hand_o6.hand` — Robonix primitive for the LinkerBot
**LinkerHand O6** five-finger dexterous hand (six axes). Drives the hand over
SocketCAN directly, with **no ROS backend**.

The LinkerHand CAN backend is **vendored** into this package
(`linkerhand_o6/vendor/`, from the official
[linkerhand-python-sdk](https://github.com/linker-bot/linkerhand-python-sdk)), so
the package is self-contained — no PyPI package exists for that SDK, and
`rbnx build` needs no network access to fetch it. See
[`linkerhand_o6/vendor/README.md`](./linkerhand_o6/vendor/README.md) for what was
copied, what was changed, and how to refresh it.

## Capabilities

| Contract | Transport | What it does |
|---|---|---|
| `robonix/primitive/hand/driver` | gRPC | lifecycle (`CMD_INIT` / `ACTIVATE` / `DEACTIVATE` / `SHUTDOWN`) |
| `robonix/primitive/hand/info` | gRPC | each axis's finger and type, so consumers can map fingers |
| `robonix/primitive/hand/move_joint` | gRPC | axis-level position control |
| `robonix/primitive/hand/set_joint_speed_limits` | gRPC | per-axis speed ceilings |
| `robonix/primitive/hand/set_joint_torque_limits` | gRPC | per-axis torque ceilings |
| `robonix/primitive/hand/get_state` | gRPC | measured positions, acquisition time, motion flag and faults (contact forces unavailable) |

The finger-level contracts (`move_finger` / `set_finger_*`) and the `state_joint` /
`state_finger` streams (`topic_out`, which would need a ROS backend this deployment
does not run) are **intentionally not provided**. Consumers read the axis↔finger
mapping from `info` and then drive `move_joint`.

All six contracts are **global** contracts resolved from the robonix source tree.
`get_state` is `capabilities/primitive/hand/get_state.v1.toml` (IDL
`hand/srv/GetHandState.srv`, added in robonix PR #398); this package ships no
`capabilities/` directory and no package-local contract or IDL, so it cannot
collide with the global contract ID.

## Axis layout

Six axes, in firmware order (which is also `info`'s order and the order any
6-vector is interpreted in):

| # | Name | Finger | Type |
|---|---|---|---|
| 0 | `thumb_cmc_pitch` | thumb | bend |
| 1 | `thumb_cmc_yaw` | thumb | oppose |
| 2 | `index_mcp_pitch` | index | bend |
| 3 | `middle_mcp_pitch` | middle | bend |
| 4 | `ring_mcp_pitch` | ring | bend |
| 5 | `pinky_mcp_pitch` | pinky | bend |

## Units

Every value crossing the gRPC surface is normalized to **[0, 1]**, per the
robonix hand contracts:

- **position** — `0` = open (extended), `1` = closed (flexed); for
  `thumb_cmc_yaw`, `0` = neutral and `1` = full opposition.
- **speed / torque limits** — `0` = min, `1` = max.

The O6 firmware itself speaks raw 0–255 per axis, and for **position its
polarity is inverted** (255 = fully open). `linkerhand_o6/hand.py` is the only
place that conversion happens; it is unit-checked against the upstream SDK's own
preset poses (its "张开" / open pose is all-255).

## State feedback (`get_state`)

`robonix/primitive/hand/get_state` is the on-demand measurement RPC (the
`state_joint` / `state_finger` streams are not served). Each call performs a
fresh acquisition; no command target or cached reply is reported as a
measurement.

| Field | How this primitive fills it |
|---|---|
| `state.joints` | One fresh 0x01 position reply: all six axes by `info` name, normalized `[0,1]` (`1` = closed), reporting the first measured sample. |
| `sampled_at_unix_s` | `time.time()` captured at the start of the acquisition, before the first query. |
| `moving` | `true` iff any axis changes by at least one firmware step (`1/255` ≈ 0.0039 normalized) between two fresh position replies at least 100 ms apart. It is a short position-difference observation, not a velocity estimate: motion slower than one step per window reads `false`, and `false` does not establish contact. |
| `faults` | One fresh 0x35 motor-fault-code reply. Empty when all six codes are `0`; otherwise one string per faulty axis (`"<axis>: motor fault code N (...)"`). Per the vendor API reference: 1 current overload, 2 over-temperature, 3 encoder error, 4 over/under-voltage; unknown nonzero codes are reported verbatim. |
| `contact_forces_valid` / `contacts` | Always `false` / `[]`. The O6 CAN SDK only exposes raw pressure-sensor counts (0–255), with no newton calibration, and the tested right-hand unit's serial number reports `touch_type = -1` (no touch sensor). The contract forbids substituting raw units, current or torque limits for newtons, so no contact force is claimed. |

If the driver is not initialized, a position or fault reply does not arrive
within 0.25 s, or a reply is shorter than six axes, `get_state` returns
`ok=false` with a reason in `message` and no state arrays are populated. The
acquisition holds the driver lock for the ~100 ms motion window so a command
cannot interleave with the two position samples.

## Configuration

Fields, units and defaults are in `config.spec`. The essentials:

- `hand_type` (`right` | `left`, default `right`) — selects the hand's CAN
  arbitration id (`0x27` right / `0x28` left). A wrong value means the hand never
  answers, and init fails on the state readback.
- `can_iface` (default `can0`) — the SocketCAN interface the hand is wired to.
- `baudrate` (default `1000000`) — CAN bitrate; the O6 firmware runs at 1 Mbps.

Every field also falls back to a matching `O6_HAND_*` env var.

## Dependencies and permissions

- Python 3.8+ with `python-can`, `numpy`, and `robonix_api`.
- **CAN permissions.** The primitive runs `ip link set …` at init to bring the
  interface up. Either bring it up beforehand —

  ```bash
  sudo ip link set can0 up type can bitrate 1000000
  ```

  — or export `PREFLIGHT_SUDO_PASS` so the internal `sudo -S` works. Bringing it
  up beforehand is preferred: then nothing here needs elevated rights.

  Note that unlike the upstream SDK, this package does **not** read a sudo
  password from a committed yaml file.
- `scripts/build.sh` creates a self-contained uv venv under `rbnx-build/venv`
  and installs all runtime deps there; `scripts/start.sh` uses it. Override the
  interpreter with `LINKERHAND_O6_PYTHON` if you already have an env.

## Build and run

```bash
bash scripts/build.sh      # rbnx codegen, generating the gRPC stubs
bash scripts/start.sh      # or let rbnx boot start it from a deployment manifest
rbnx caps -v | grep hand   # check all 6 capabilities registered and the provider is ACTIVE
```

Shutdown is handled by the Driver's `CMD_SHUTDOWN` (`on_shutdown` opens the hand
and releases the CAN handle). There is no cleanup beyond that, so no
`scripts/stop.sh` is provided. The CAN interface is deliberately left **up** on
shutdown — it may be shared with other devices on the bus.

## Tests

`tests/test_get_state.py` runs without CAN or a physical hand: it covers the
`get_state` field mapping, fresh-reply vs cached-reply behaviour, timeout/short
reply handling, and compatibility of `info` / `move_joint` / `set_joint_*_limits`
with the regenerated global stubs.

```bash
bash scripts/test.sh
```

## Safety

- Do the read-only checks first (`info` / `get_state`) before commanding `move_joint`.
- For the first open/close, lower the ceiling with `set_joint_torque_limits` to avoid
  pinching a finger or damaging a knuckle.
- Shut down any other controller (the LinkerHand ROS/ROS2 SDK, a mocap glove, the
  vendor GUI) before starting this primitive — two writers on one CAN bus fight
  over the hand.
- Providers stop hardware output on input timeout, process exit, or `CMD_SHUTDOWN`.

## Layout

```
package_manifest.yaml   config.spec   README.md   README_CN.md
scripts/{build.sh, start.sh, test.sh}
linkerhand_o6/
  __init__.py   main.py            # robonix contract surface
  hand.py                          # normalized [0,1] wrapper
  vendor/                          # vendored LinkerHand SDK — see its README
    linker_hand_o6_can.py  color_msg.py  can_iface.py  UPSTREAM_COMMIT
tests/test_get_state.py            # no-hardware state/handler tests
```

## License

MulanPSL-2.0. The vendored files retain their upstream licensing — see
`linkerhand_o6/vendor/README.md`.
