# SPDX-License-Identifier: MulanPSL-2.0
"""Normalized [0,1] wrapper over the vendored LinkerHand O6 CAN backend.

The robonix hand contracts speak normalized [0,1] per axis: for position
1 = closed / 0 = open, for speed and torque 1 = max / 0 = min. The O6 firmware
speaks raw 0–255 per axis, and for position its polarity is *inverted* —
255 = fully open, 0 = fully closed (see `O6_positions.yaml` upstream, where the
"张开" / open pose is all-255 and "握拳" / fist is near-0). Speed and torque are
not inverted: 255 = max.

Everything above this module works in contract units; everything below it works
in firmware units. That is the whole reason this file exists.
"""
from __future__ import annotations

import time

from .vendor.can_iface import ensure_can_up
from .vendor.linker_hand_o6_can import LinkerHandO6Can

# Control-axis layout in firmware order (CAN frame byte order for 0x01), taken
# from the upstream backend's get_finger_order(). Index i here is byte i there.
AXIS_NAMES = [
    "thumb_cmc_pitch",
    "thumb_cmc_yaw",
    "index_mcp_pitch",
    "middle_mcp_pitch",
    "ring_mcp_pitch",
    "pinky_mcp_pitch",
]
NUM_AXES = len(AXIS_NAMES)

# CAN arbitration ids the O6 listens on, per hand side (upstream
# LinkerHandApi.__init__). Not configurable on the hand.
_HAND_IDS = {"right": 0x27, "left": 0x28}

_RAW_MIN, _RAW_MAX = 0, 255

# On-demand state reads wait for a reply to THIS query. The vendored backend's
# receive thread updates x01/x35 asynchronously, so reading those attributes
# right after send_frame can return the previous frame. These are per-query
# timeouts, not stream rates.
_STATE_REPLY_TIMEOUT_S = 0.25
_REPLY_POLL_S = 0.002


def _clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else (1.0 if value > 1.0 else value)


def _pos_to_raw(value: float) -> int:
    """Normalized position [0,1] (1=closed) → firmware 0–255 (255=open)."""
    return int(round((1.0 - _clamp01(value)) * (_RAW_MAX - _RAW_MIN) + _RAW_MIN))


def _raw_to_pos(raw: float) -> float:
    """Firmware 0–255 (255=open) → normalized position [0,1] (1=closed)."""
    return _clamp01(1.0 - (float(raw) - _RAW_MIN) / (_RAW_MAX - _RAW_MIN))


def _limit_to_raw(value: float) -> int:
    """Normalized speed/torque limit [0,1] (1=max) → firmware 0–255. Not
    inverted, unlike position."""
    return int(round(_clamp01(value) * (_RAW_MAX - _RAW_MIN) + _RAW_MIN))


def _raw_to_limit(raw: float) -> float:
    """Firmware 0–255 speed/torque → normalized [0,1] (1=max)."""
    return _clamp01((float(raw) - _RAW_MIN) / (_RAW_MAX - _RAW_MIN))


class LinkerHandO6:
    """LinkerHand O6 six-axis dexterous hand, in normalized [0,1] units.

    Deliberately shaped like `beingbeyond_d1_sdk.dex_hand.DexHand` — the same
    method names and the same [0,1] conventions — so consumers written against
    that surface (and the skills in this ecosystem) port over unchanged.
    """

    def __init__(self, *, hand_type: str = "right", can_iface: str = "can0",
                 baudrate: int = 1_000_000) -> None:
        hand_type = hand_type.lower()
        if hand_type not in _HAND_IDS:
            raise ValueError(f"hand_type must be right|left, got {hand_type!r}")

        # Fatal here by design: the vendored backend's own bring-up path only
        # warns, and a bus that never came up would otherwise look like a
        # hand that accepts commands and never moves.
        ensure_can_up(can_iface, baudrate)

        self.hand_type = hand_type
        self.can_iface = can_iface
        self.joint_names = list(AXIS_NAMES)
        self.num_joints = NUM_AXES
        self._backend = LinkerHandO6Can(
            can_id=_HAND_IDS[hand_type], can_channel=can_iface, baudrate=baudrate,
        )

    # ── identification ───────────────────────────────────────────────────────
    @property
    def serial_number(self) -> str:
        try:
            return self._backend.get_serial_number()
        except Exception:  # noqa: BLE001 — informational only
            return "-1"

    @property
    def firmware_version(self):
        try:
            return self._backend.get_version()
        except Exception:  # noqa: BLE001 — informational only
            return None

    # ── fresh replies / position ─────────────────────────────────────────────
    def _wait_for_update(self, attr: str, trigger, timeout: float) -> list[int]:
        """Run one request and return its reply, never the cached previous one.

        The vendored backend's receive thread replaces `backend.<attr>` with a
        new list whenever a matching frame arrives (`process_response`), so list
        identity — not value — tells us a reply to THIS request arrived even if
        the measured values did not change. Raises TimeoutError when no fresh
        reply arrives within `timeout` seconds.
        """
        backend = self._backend
        previous = getattr(backend, attr)
        deadline = time.monotonic() + timeout
        trigger()
        while True:
            current = getattr(backend, attr)
            if current is not previous:
                return list(current)
            if time.monotonic() >= deadline:
                raise TimeoutError(f"no fresh CAN reply for {attr} within {timeout:.3f}s")
            time.sleep(_REPLY_POLL_S)

    def read_joint_pos(self, timeout: float = _STATE_REPLY_TIMEOUT_S) -> list[float]:
        """Current axis positions, [0,1] with 1 = closed, in AXIS_NAMES order.

        Sends a fresh 0x01 query and waits for the reply to that query. Raises
        TimeoutError if no fresh reply arrives and ValueError if the reply is
        shorter than the six axes.
        """
        raw = self._wait_for_update("x01", self._backend.get_current_status, timeout)
        if len(raw) < NUM_AXES:
            raise ValueError(f"position reply has {len(raw)} values, expected {NUM_AXES}")
        return [_raw_to_pos(v) for v in raw[:NUM_AXES]]

    def read_faults(self, timeout: float = _STATE_REPLY_TIMEOUT_S) -> list[int]:
        """Per-axis O6 motor fault codes (0 = no fault) from a fresh 0x35 reply.

        Raises TimeoutError if no fresh reply arrives and ValueError if the
        reply is shorter than the six axes.
        """
        raw = self._wait_for_update("x35", self._backend.get_fault, timeout)
        if len(raw) < NUM_AXES:
            raise ValueError(f"fault reply has {len(raw)} codes, expected {NUM_AXES}")
        return [int(v) for v in raw[:NUM_AXES]]

    def set_joint_pos(self, joint_pos) -> None:
        """Command axis positions, [0,1] with 1 = closed, in AXIS_NAMES order."""
        if len(joint_pos) != NUM_AXES:
            raise ValueError(f"expected {NUM_AXES} axis values, got {len(joint_pos)}")
        self._backend.set_joint_positions([_pos_to_raw(v) for v in joint_pos])

    # ── speed / torque limits ────────────────────────────────────────────────
    def get_speed(self) -> list[float]:
        raw = self._backend.get_speed()[:NUM_AXES]
        return [_raw_to_limit(v) for v in raw]

    def set_speed(self, speed) -> None:
        if len(speed) != NUM_AXES:
            raise ValueError(f"expected {NUM_AXES} speed values, got {len(speed)}")
        self._backend.set_speed(speed=[_limit_to_raw(v) for v in speed])

    def get_torque(self) -> list[float]:
        raw = self._backend.get_torque()[:NUM_AXES]
        return [_raw_to_limit(v) for v in raw]

    def set_torque(self, torque) -> None:
        if len(torque) != NUM_AXES:
            raise ValueError(f"expected {NUM_AXES} torque values, got {len(torque)}")
        self._backend.set_torque(torque=[_limit_to_raw(v) for v in torque])

    # ── convenience poses ────────────────────────────────────────────────────
    def open_hand(self) -> None:
        """Fully open — the safe rest pose."""
        self.set_joint_pos([0.0] * NUM_AXES)
        time.sleep(0.1)

    # ── diagnostics ──────────────────────────────────────────────────────────
    def get_temperature(self) -> list[int]:
        """Per-axis motor temperature, raw firmware units (°C)."""
        return list(self._backend.get_temperature())[:NUM_AXES]

    def get_fault(self) -> list[int]:
        """Per-axis motor fault codes (0 = no fault), from a fresh 0x35 reply."""
        return self.read_faults()

    # ── teardown ─────────────────────────────────────────────────────────────
    def close_can(self) -> None:
        """Stop the backend's receive thread and drop the bus handle. The CAN
        interface itself is left up — it may be shared, and raising it needed
        privileges we should not spend again on the way down."""
        try:
            self._backend.close_can_interface()
        except Exception:  # noqa: BLE001 — teardown is best-effort
            pass
