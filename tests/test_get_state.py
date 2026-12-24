# SPDX-License-Identifier: MulanPSL-2.0
"""No-hardware tests for the O6 hand state path and the global hand contracts.

Run with `bash scripts/test.sh` (after `bash scripts/build.sh`, or with a Python
env that has robonix_api, grpcio, python-can and numpy). No CAN interface or
physical hand is opened: the handlers are exercised with an in-memory fake hand
and the fresh-reply logic with an in-memory fake CAN backend.
"""
from __future__ import annotations

import os
import sys
import time
import unittest
from unittest import mock

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PKG_ROOT not in sys.path:
    sys.path.insert(0, PKG_ROOT)

# Importing main constructs the Primitive, which adds rbnx-build/codegen paths
# to sys.path; hand_pb2 / robonix_contracts_pb2_grpc can be imported afterwards.
import linkerhand_o6.main as hand_main  # noqa: E402
import hand_pb2  # noqa: E402
from robonix_contracts_pb2_grpc import RobonixPrimitiveHandGetState  # noqa: E402

from linkerhand_o6.hand import LinkerHandO6  # noqa: E402

AXIS_NAMES = [axis[0] for axis in hand_main._AXES]


class FakeHand:
    """In-memory stand-in for LinkerHandO6 (no CAN, no hardware)."""

    def __init__(self, positions=None, faults=None, fail=None):
        self.positions = positions if positions is not None else [[0.0] * 6, [0.0] * 6]
        self.faults = faults if faults is not None else [0] * 6
        self.fail = fail
        self.position_reads = 0
        self.fault_reads = 0
        self.first_read_at = None
        self.speed = [0.5] * 6
        self.torque = [0.5] * 6
        self.commanded = None

    def read_joint_pos(self):
        if self.fail == "position":
            raise TimeoutError("no position reply")
        if self.first_read_at is None:
            self.first_read_at = time.time()
        idx = min(self.position_reads, len(self.positions) - 1)
        self.position_reads += 1
        return list(self.positions[idx])

    def read_faults(self):
        if self.fail == "fault":
            raise TimeoutError("no fault reply")
        self.fault_reads += 1
        return list(self.faults)

    def get_speed(self):
        return list(self.speed)

    def get_torque(self):
        return list(self.torque)

    def set_joint_pos(self, positions):
        self.commanded = list(positions)

    def set_speed(self, speed):
        self.speed = list(speed)

    def set_torque(self, torque):
        self.torque = list(torque)


class HandlerTestBase(unittest.TestCase):
    def setUp(self):
        self._saved_hand = hand_main._hand
        self._saved_targets = list(hand_main._targets)
        self._saved_window = hand_main._MOTION_WINDOW_S
        hand_main._hand = None
        hand_main._targets[:] = [0.0] * 6
        # The production window only paces real hardware; unit tests need not wait.
        hand_main._MOTION_WINDOW_S = 0.0

    def tearDown(self):
        hand_main._MOTION_WINDOW_S = self._saved_window
        hand_main._hand = self._saved_hand
        hand_main._targets[:] = self._saved_targets

    def read_state(self):
        return hand_main.get_state(hand_pb2.GetHandState_Request(), None)


class GetStateMappingTest(HandlerTestBase):
    def test_stationary_state_maps_every_axis_by_name(self):
        values = [0.0, 0.25, 0.5, 0.75, 1.0, 0.125]
        fake = FakeHand(positions=[values, list(values)])
        hand_main._hand = fake

        resp = self.read_state()

        self.assertTrue(resp.ok)
        self.assertEqual(resp.message, "")
        self.assertEqual([j.name for j in resp.state.joints], AXIS_NAMES)
        self.assertEqual([j.value for j in resp.state.joints], values)
        self.assertFalse(resp.moving)
        self.assertEqual(fake.position_reads, 2)
        self.assertEqual(fake.fault_reads, 1)

    def test_moving_true_on_one_firmware_step_between_samples(self):
        first = [0.0] * 6
        second = [0.0] * 6
        second[2] = 1.0 / 255.0
        fake = FakeHand(positions=[first, second])
        hand_main._hand = fake

        resp = self.read_state()

        self.assertTrue(resp.ok)
        self.assertTrue(resp.moving)
        # The reported joints are the first (acquisition-start) measured sample.
        self.assertEqual([j.value for j in resp.state.joints], first)

    def test_moving_false_when_both_samples_match(self):
        values = [1.0 / 255.0 * i for i in range(6)]
        fake = FakeHand(positions=[values, list(values)])
        hand_main._hand = fake

        resp = self.read_state()

        self.assertTrue(resp.ok)
        self.assertFalse(resp.moving)

    def test_sampled_at_is_before_the_first_position_query(self):
        fake = FakeHand(positions=[[0.5] * 6, [0.5] * 6])
        hand_main._hand = fake
        # The handler takes the timestamp first, then the fake hand reads the
        # clock when its first query begins.
        with mock.patch.object(hand_main.time, "time", side_effect=[1000.0, 1000.5]):
            resp = self.read_state()

        self.assertTrue(resp.ok)
        self.assertEqual(resp.sampled_at_unix_s, 1000.0)
        self.assertEqual(fake.first_read_at, 1000.5)

    def test_contact_forces_are_explicitly_unavailable(self):
        fake = FakeHand(positions=[[0.5] * 6, [0.5] * 6])
        hand_main._hand = fake

        resp = self.read_state()

        self.assertTrue(resp.ok)
        self.assertFalse(resp.contact_forces_valid)
        self.assertEqual(list(resp.contacts), [])

    def test_fault_codes_are_decoded_per_axis(self):
        fake = FakeHand(
            positions=[[0.2] * 6, [0.2] * 6],
            faults=[0, 1, 0, 2, 0, 4],
        )
        hand_main._hand = fake

        resp = self.read_state()

        self.assertTrue(resp.ok)
        self.assertEqual(
            list(resp.faults),
            [
                "thumb_cmc_yaw: motor fault code 1 (current overload)",
                "middle_mcp_pitch: motor fault code 2 (over-temperature)",
                "pinky_mcp_pitch: motor fault code 4 (over/under-voltage)",
            ],
        )

    def test_zero_fault_codes_report_empty_faults(self):
        fake = FakeHand(faults=[0] * 6)
        hand_main._hand = fake

        resp = self.read_state()

        self.assertTrue(resp.ok)
        self.assertEqual(list(resp.faults), [])

    def test_unknown_fault_code_is_reported_verbatim(self):
        fake = FakeHand(faults=[0, 0, 0, 0, 9, 0])
        hand_main._hand = fake

        resp = self.read_state()

        self.assertTrue(resp.ok)
        self.assertEqual(list(resp.faults), ["ring_mcp_pitch: motor fault code 9"])

    def test_not_initialized_is_ok_false(self):
        hand_main._hand = None

        resp = self.read_state()

        self.assertFalse(resp.ok)
        self.assertIn("not initialized", resp.message)
        self.assertEqual(len(resp.state.joints), 0)
        self.assertFalse(resp.moving)
        self.assertEqual(list(resp.faults), [])
        self.assertFalse(resp.contact_forces_valid)
        self.assertEqual(list(resp.contacts), [])

    def test_position_timeout_is_ok_false(self):
        hand_main._hand = FakeHand(fail="position")

        resp = self.read_state()

        self.assertFalse(resp.ok)
        self.assertIn("read state failed", resp.message)
        self.assertIn("no position reply", resp.message)
        self.assertEqual(len(resp.state.joints), 0)

    def test_fault_timeout_is_ok_false(self):
        hand_main._hand = FakeHand(fail="fault")

        resp = self.read_state()

        self.assertFalse(resp.ok)
        self.assertIn("read state failed", resp.message)
        self.assertIn("no fault reply", resp.message)
        self.assertEqual(len(resp.state.joints), 0)

    def test_short_fault_reply_is_ok_false(self):
        hand_main._hand = FakeHand(faults=[0, 1, 2])

        resp = self.read_state()

        self.assertFalse(resp.ok)
        self.assertIn("fault reply has 3 codes, expected 6", resp.message)

    def test_short_position_reply_is_ok_false(self):
        hand_main._hand = FakeHand(positions=[[0.1, 0.2, 0.3], [0.1, 0.2, 0.3]])

        resp = self.read_state()

        self.assertFalse(resp.ok)
        self.assertIn("expected 6 axes", resp.message)


class ContractCompatibilityTest(HandlerTestBase):
    """The other joint-level handlers must still line up with current codegen."""

    def test_generated_contract_stub_is_get_hand_state(self):
        self.assertEqual(
            [f.name for f in hand_pb2.GetHandState_Response.DESCRIPTOR.fields],
            [
                "ok",
                "message",
                "state",
                "sampled_at_unix_s",
                "moving",
                "faults",
                "contact_forces_valid",
                "contacts",
            ],
        )
        self.assertEqual([f.name for f in hand_pb2.GetHandState_Request.DESCRIPTOR.fields], [])
        self.assertEqual(
            [f.name for f in hand_pb2.ContactForce.DESCRIPTOR.fields], ["name", "force_n"]
        )
        self.assertTrue(callable(getattr(RobonixPrimitiveHandGetState, "GetHandState", None)))

    def test_info_still_lists_six_axes(self):
        hand_main._hand = FakeHand()

        resp = hand_main.info(hand_pb2.GetHandInfo_Request(), None)

        self.assertTrue(resp.ok)
        self.assertEqual([j.name for j in resp.joints], AXIS_NAMES)
        self.assertEqual([j.finger for j in resp.joints], [a[1] for a in hand_main._AXES])

    def test_move_joint_still_accepts_axis_name(self):
        fake = FakeHand()
        hand_main._hand = fake

        resp = hand_main.move_joint(
            hand_pb2.MoveJoint_Request(
                targets=[hand_pb2.JointValue(name="index_mcp_pitch", value=0.25)]
            ),
            None,
        )

        self.assertTrue(resp.ok)
        self.assertEqual(fake.commanded, [0.0, 0.0, 0.25, 0.0, 0.0, 0.0])

    def test_move_joint_still_rejects_unknown_axis(self):
        hand_main._hand = FakeHand()

        resp = hand_main.move_joint(
            hand_pb2.MoveJoint_Request(
                targets=[hand_pb2.JointValue(name="no_such_axis", value=0.25)]
            ),
            None,
        )

        self.assertFalse(resp.ok)
        self.assertIn("unknown axis name", resp.message)

    def test_joint_limit_handlers_still_work(self):
        fake = FakeHand()
        hand_main._hand = fake

        speed = hand_main.set_joint_speed_limits(
            hand_pb2.SetJointSpeedLimits_Request(
                limits=[hand_pb2.JointValue(name="thumb_cmc_pitch", value=0.8)]
            ),
            None,
        )
        torque = hand_main.set_joint_torque_limits(
            hand_pb2.SetJointTorqueLimits_Request(
                limits=[hand_pb2.JointValue(name="pinky_mcp_pitch", value=0.1)]
            ),
            None,
        )

        self.assertTrue(speed.ok)
        self.assertTrue(torque.ok)
        self.assertEqual(fake.speed, [0.8, 0.5, 0.5, 0.5, 0.5, 0.5])
        self.assertEqual(fake.torque, [0.5, 0.5, 0.5, 0.5, 0.5, 0.1])


class FakeBackend:
    """In-memory stand-in for LinkerHandO6Can's receive-thread caches."""

    def __init__(self, position_reply=None, fault_reply=None, respond=True):
        self.x01 = [0] * 6
        self.x35 = [0] * 6
        self.position_reply = position_reply if position_reply is not None else [255] * 6
        self.fault_reply = fault_reply if fault_reply is not None else [0] * 6
        self.respond = respond

    def get_current_status(self):
        if self.respond:
            self.x01 = list(self.position_reply)
        return self.x01

    def get_fault(self):
        if self.respond:
            self.x35 = list(self.fault_reply)
        return self.x35


class FreshReplyTest(unittest.TestCase):
    def make_hand(self, backend):
        # Only the request/reply path is exercised; __init__ (which opens CAN)
        # is deliberately skipped.
        hand = object.__new__(LinkerHandO6)
        hand._backend = backend
        return hand

    def test_read_joint_pos_returns_fresh_reply_not_cached_one(self):
        backend = FakeBackend(position_reply=[255] * 6)  # cached x01 is [0] * 6
        hand = self.make_hand(backend)

        positions = hand.read_joint_pos(timeout=0.2)

        self.assertEqual(positions, [0.0] * 6)  # 255 = open, not the stale closed [1.0]

    def test_read_joint_pos_times_out_instead_of_returning_cached_value(self):
        backend = FakeBackend(respond=False)
        backend.x01 = [0] * 6  # cached closed reading; no fresh reply arrives
        hand = self.make_hand(backend)

        with self.assertRaises(TimeoutError):
            hand.read_joint_pos(timeout=0.03)

    def test_read_joint_pos_rejects_short_reply(self):
        hand = self.make_hand(FakeBackend(position_reply=[255, 255, 255]))

        with self.assertRaises(ValueError):
            hand.read_joint_pos(timeout=0.2)

    def test_read_faults_returns_fresh_reply(self):
        backend = FakeBackend(fault_reply=[0, 1, 0, 0, 0, 0])
        hand = self.make_hand(backend)

        self.assertEqual(hand.read_faults(timeout=0.2), [0, 1, 0, 0, 0, 0])

    def test_read_faults_times_out_instead_of_returning_cached_value(self):
        backend = FakeBackend(respond=False)
        backend.x35 = [0, 1, 0, 0, 0, 0]  # stale fault code; no fresh reply arrives
        hand = self.make_hand(backend)

        with self.assertRaises(TimeoutError):
            hand.read_faults(timeout=0.03)

    def test_read_faults_rejects_short_reply(self):
        hand = self.make_hand(FakeBackend(fault_reply=[0, 1]))

        with self.assertRaises(ValueError):
            hand.read_faults(timeout=0.2)


if __name__ == "__main__":
    unittest.main()
