# SPDX-License-Identifier: MulanPSL-2.0
"""CAN interface bring-up — replacement for the upstream SDK's ``utils.open_can``.

The vendored ``linker_hand_o6_can`` module expects an ``OpenCan`` collaborator
that can raise a SocketCAN interface and report its state. Upstream's version
reads the sudo password from ``LinkerHand/config/setting.yaml`` (``PASSWORD:``,
committed in plaintext). This package does not ship that yaml, so the class is
reimplemented here with the same call surface but the robonix convention for
privilege escalation: the ``PREFLIGHT_SUDO_PASS`` env var, matching how the
other CAN-attached primitives in this ecosystem work.

Prefer bringing ``can0`` up out-of-band (systemd, or a one-off ``sudo ip link
set can0 up type can bitrate 1000000``) and leaving ``PREFLIGHT_SUDO_PASS``
unset — then nothing here needs elevated rights at all.
"""
from __future__ import annotations

import os
import subprocess
import time

DEFAULT_BITRATE = 1_000_000

# `ip` is not on a non-login shell's PATH on every distro; the absolute path is
# what the upstream SDK uses too.
_IP = "/usr/sbin/ip"


def _run(argv, *, stdin_text=None):
    proc = subprocess.run(
        argv, input=stdin_text, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    return proc.returncode, (proc.stdout or "").strip()


def _run_privileged(argv):
    """Run argv as root. Already-root → direct; otherwise sudo, feeding
    PREFLIGHT_SUDO_PASS on stdin when it is set (non-interactive `sudo -S`)."""
    if os.geteuid() == 0:
        return _run(argv)
    password = os.environ.get("PREFLIGHT_SUDO_PASS", "")
    if password:
        return _run(["sudo", "-S", *argv], stdin_text=password + "\n")
    # No password available: try passwordless sudo (NOPASSWD rule / cached
    # credentials) and let the caller report the failure if there is none.
    return _run(["sudo", "-n", *argv])


def is_up(iface: str) -> bool:
    """True when the interface exists and its operstate reads up/unknown.
    SocketCAN devices report `unknown` rather than `up` on some kernels."""
    try:
        with open(f"/sys/class/net/{iface}/operstate", "r") as fh:
            return fh.read().strip() in ("up", "unknown")
    except OSError:
        return False


def ensure_can_up(iface: str, bitrate: int = DEFAULT_BITRATE) -> None:
    """Bring `iface` up as a CAN device at `bitrate`, unless already up.

    Raises RuntimeError with the `ip` output on failure — an unusable bus must
    surface as a failed init, not as silently dropped frames later. Upstream's
    equivalent swallows every exception, which is why this is reimplemented.
    """
    if is_up(iface):
        return
    if not os.path.exists(f"/sys/class/net/{iface}"):
        raise RuntimeError(
            f"CAN interface {iface!r} does not exist — is the USB-CAN adapter "
            f"plugged in and its driver loaded? (`ip -br link` to list)"
        )
    _run_privileged([_IP, "link", "set", iface, "down"])
    rc, out = _run_privileged(
        [_IP, "link", "set", iface, "type", "can", "bitrate", str(bitrate), "restart-ms", "100"]
    )
    if rc != 0:
        raise RuntimeError(f"configuring {iface} at {bitrate} bps failed: {out}")
    rc, out = _run_privileged([_IP, "link", "set", iface, "up"])
    if rc != 0:
        raise RuntimeError(f"bringing {iface} up failed: {out}")
    time.sleep(0.2)  # give the link a moment before the first frame
    if not is_up(iface):
        raise RuntimeError(f"{iface} still not up after `ip link set {iface} up`")


class OpenCan:
    """Drop-in for the upstream SDK's ``utils.open_can.OpenCan``.

    Only the three methods the vendored O6 backend actually calls are provided.
    ``load_yaml`` is accepted and ignored — it exists so the vendored file's
    ``OpenCan(load_yaml=yaml)`` call site stays byte-identical to upstream.
    """

    def __init__(self, load_yaml=None, bitrate: int = DEFAULT_BITRATE) -> None:
        _ = load_yaml
        self.bitrate = bitrate

    def open_can(self, can: str = "can0") -> None:
        # Called from the vendored backend's connect + reconnect paths, where an
        # exception would abort a retry that might otherwise recover. Keep it
        # non-fatal there; the primitive calls ensure_can_up() directly at init,
        # where failure IS fatal.
        try:
            ensure_can_up(can, self.bitrate)
        except RuntimeError as exc:
            print(f"[o6_hand] CAN bring-up for {can} failed: {exc}", flush=True)

    def close_can(self, can: str = "can0") -> bool:
        if not is_up(can):
            return False
        rc, _out = _run_privileged([_IP, "link", "set", can, "down"])
        return rc == 0

    def is_can_up_sysfs(self, interface: str = "can0") -> bool:
        return is_up(interface)
