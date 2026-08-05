# Runtime config accepted by the LinkerHand O6 dexterous-hand primitive.
#
# This file documents the mapping passed as this package's `config:` value in
# robonix_manifest.yaml. It is documentation for deployers and tooling; the
# provider continues to parse and validate the values in its own code
# (each key also falls back to the matching O6_HAND_* env var).

config:
  # string, right | left, default: right (env: O6_HAND_TYPE).
  # Which physical hand this instance drives. Selects the hand's CAN
  # arbitration id — 0x27 for the right hand, 0x28 for the left. A wrong value
  # means the hand never answers, so init fails on the state readback.
  hand_type: right

  # string, default: can0 (env: O6_HAND_CAN).
  # SocketCAN interface the hand is wired to. The primitive brings this
  # interface up at init (`ip link set …`); if not run as root, export
  # PREFLIGHT_SUDO_PASS or bring the interface up beforehand.
  can_iface: can0

  # int, default: 1000000 (env: O6_HAND_BAUD).
  # CAN bitrate for the hand link. The O6 firmware runs at 1 Mbps; this is
  # also the bitrate the interface is configured with when brought up here.
  baudrate: 1000000
