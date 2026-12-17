"""Test the full path from color calculation to the serialized datagram offline."""
import asyncio
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch

from support import HOST, MAC, LocalTest, const, profiles, wait_for
from wiz_unit import connection
from wiz_unit.connection import Connection, DeviceError, WrongDevice
from wiz_unit.controller import normalized
from wiz_unit.frames import FrameError, check_colors, make_frame, rainbow, validate_write


class FrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = profiles.load_profile(const.DEFAULT_SHA)

    def test_complete_cycle_matches_reference(self):
        # SHA-256 of the 36 calibrated reference step lists, encoded as compact JSON.
        expected = 'f9adb508b1118189c098a4229eb4ce8e5fceb62a012d867ea39e8e441d1dca04'
        result = []
        for index in range(36):
            msg = make_frame(self.lib, MAC, rainbow(-10 * index, 8, 15), activate=index == 0)
            params = msg['params']
            self.assertEqual((msg['method'], params['mac'], params['sceneId']), ('setPilot', MAC, 256))
            self.assertEqual(params.get('state'), True if index == 0 else None)
            elm = params['elm']
            self.assertEqual((elm['modifier'], elm['support']), (100, 17))
            self.assertEqual(len(elm['steps']), 8)
            self.assertTrue(all(len(step) == 13 for step in elm['steps']))
            self.assertEqual(elm['steps'][0], [0, 0, 0, 0, 255, 10, 0, 100, 0, 0, 0, 0, 1])
            result.append(elm['steps'])
        self.assertEqual(hashlib.sha256(json.dumps(result, separators=(',', ':')).encode()).hexdigest(), expected)
        self.assertEqual(result[0][1][1:4], [255, 0, 0])
        self.assertEqual(result[3][3][1:4], [255, 0, 0])
        self.assertEqual(result[9][7][1:4], [255, 0, 0])

    def test_count_limits_equal_colors_and_int_validation(self):
        for n in range(2, 13):
            message = make_frame(self.lib, MAC, [(0, 0, 0)] * (n - 1), activate=True)
            self.assertEqual(len(message['params']['elm']['steps']), n)
        for row in ([255, 0], [0.0, 0, 1], [0, True, 1], [256, 0, 1], [-1, 0, 1], 'red'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                check_colors([row], 2)
        for n in (1, 13, 8.2, False):
            with self.assertRaises(ValueError):
                rainbow(0, n, 15)

    def test_gate_blocks_invalid_writes(self):
        msg = make_frame(self.lib, MAC, rainbow(0, 8, 15), activate=True)
        for defect in ('slot', 'channels', 'length', 'count', 'extra', 'off', 'support', 'mac'):
            bad = deepcopy(msg)
            params = bad['params']
            elm = params['elm']
            if defect == 'slot':
                params['sceneId'] = const.SLOT + 1
            elif defect == 'channels':
                elm['steps'][0][5] = 0
            elif defect == 'length':
                elm['steps'][0].insert(8, 0)
            elif defect == 'count':
                elm['steps'].pop()
            elif defect == 'extra':
                params['mode'] = 'custom'
            elif defect == 'off':
                params['state'] = False
            elif defect == 'support':
                elm['support'] = 0
            else:
                params['mac'] = '000000000000'
            with self.subTest(defect=defect), self.assertRaises(FrameError):
                validate_write(bad, MAC, 8)

    def test_no_rounding_unexpected_inputs(self):
        self.assertEqual(normalized({'interval': .5, 'speed': 10.0}), {'interval': .5, 'speed': 10})
        for bad in [{'interval': .1}, {'speed': 0}, {'speed': True}, {'spacing': 2.5},
                    {'speed': float('nan')}, {'interval': .301}, {'slot': 256}]:
            with self.assertRaises(ValueError):
                normalized(bad)


class WireTests(LocalTest):
    async def test_read_only_setup_and_close(self):
        ctrl = await self.make_controller()
        self.assertEqual([m['method'] for m in self.lamp.messages], ['getSystemConfig', 'getPilot'])
        self.assertFalse(ctrl.on)
        self.assertFalse(ctrl.running)
        self.assertEqual(ctrl.link.mac, MAC)
        self.assertEqual(ctrl.link.model, 'ESP25_MHORGB_01')
        self.assertEqual(ctrl.values, {'interval': .5, 'speed': 10, 'spacing': 15})
        await ctrl.close()
        await ctrl.close()
        self.assertTrue(all(t.closed for t in self.lamp.transports))
        self.assertEqual(self.lamp.writes, [])

    async def test_concurrent_starts_live_control_and_off(self):
        ctrl = await self.make_controller()
        await asyncio.gather(*(ctrl.start() for _ in range(6)))
        self.assertEqual(len(self.lamp.writes), 1)
        task = ctrl._task
        await ctrl.start(speed=15, interval=.25)
        self.assertIs(task, ctrl._task)
        await self.next_frame()
        colors = self.lamp.writes[-1]['elm']['steps']
        self.assertEqual(colors[2][1:4], [255, 0, 0])
        self.assertNotIn('state', self.lamp.writes[-1])
        self.assertEqual([x['method'] for x in self.lamp.messages[-2:]], ['getPilot', 'setPilot'])
        await ctrl.turn_off()
        self.assertFalse(self.lamp.state)
        self.assertTrue(task.done())
        self.assertFalse(ctrl.running)
        self.assertEqual(self.lamp.writes[-1], {'state': False, 'mac': MAC})

    async def test_static_replaces_loop_and_preserves_white(self):
        ctrl = await self.make_controller()
        await ctrl.start()
        with self.assertRaises(ValueError):
            await ctrl.set_segments([[80, 40, 0]] * 8)
        self.assertTrue(ctrl.running)
        with self.assertRaises(ValueError):
            await ctrl.start(speed=30, spacing=121)
        self.assertEqual(ctrl.values['speed'], 10)
        await ctrl.set_segments([[40, 60, 80]] * 7)
        self.assertFalse(ctrl.running)
        self.assertTrue(ctrl.on)
        rows = self.lamp.writes[-1]['elm']['steps']
        self.assertEqual(rows[0], list(const.FIXED_WHITE))
        self.assertEqual([r[1:4] for r in rows[1:]], [[40, 60, 80]] * 7)
        self.assertEqual(len(self.lamp.writes), 2)

    async def test_stop_freezes_and_repeated_stop_no_io(self):
        ctrl = await self.make_controller()
        await ctrl.start()
        task = ctrl._task
        count = len(self.lamp.messages)
        await ctrl.stop()
        await ctrl.stop()
        self.assertTrue(task.done())
        self.assertTrue(self.lamp.state)
        self.assertEqual(count, len(self.lamp.messages))
        ctrl.change(speed=15, spacing=20)
        self.assertEqual(count, len(self.lamp.messages))

    async def test_external_off_stops_before_next_write(self):
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.state = False
        await wait_for(lambda: not ctrl.running)
        self.assertFalse(ctrl.on)
        self.assertFalse(self.lamp.state)
        self.assertEqual(len(self.lamp.writes), 1)
        self.lamp.state = True
        await ctrl.refresh()
        self.assertTrue(ctrl.on)
        self.assertFalse(ctrl.running)

    async def test_external_scene_change(self):
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        await self.next_frame()
        self.lamp.scene = 0
        await wait_for(lambda: not ctrl.running)
        self.assertEqual(len(self.lamp.writes), 2)
        self.assertTrue(ctrl.on)

    async def test_no_scene_or_mac_in_pilot(self):
        self.lamp.report_scene = self.lamp.report_mac = False
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        await self.next_frame()
        self.assertTrue(ctrl.running)
        await ctrl.stop()
        self.assertEqual(len(self.lamp.writes), 2)

    async def test_identity_mismatch(self):
        ctrl = await self.make_controller()
        self.lamp.mac = '02bb11223344'
        with self.assertRaises(WrongDevice):
            await ctrl.start()
        self.assertFalse(ctrl.running)
        self.assertEqual(self.lamp.writes, [])

    async def test_missing_state_forbids_writes(self):
        self.lamp.invalid_state = True
        link = Connection(self.lib, HOST, 8)
        self.addAsyncCleanup(link.close)
        with self.assertRaises(DeviceError):
            await link.initialize()
        self.assertEqual(self.lamp.writes, [])

    async def test_negative_ack_and_recovery(self):
        ctrl = await self.make_controller()
        self.lamp.reject.add('setPilot')
        with self.assertRaises(DeviceError):
            await ctrl.start()
        self.assertFalse(ctrl.available)
        self.assertFalse(ctrl.running)
        self.lamp.reject.clear()
        await ctrl.refresh()
        self.assertTrue(ctrl.available)
        self.assertFalse(ctrl.running)

    async def test_read_timeout_skips_a_frame_and_resumes_without_restart(self):
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        worker = ctrl._task
        original = self.lamp.transports[-1]
        self.lamp.drop.add('getPilot')
        with patch.object(connection, 'READ_TIMEOUT', .04):
            await wait_for(lambda: original.closed)
            self.assertTrue(ctrl.running)
            self.assertEqual(len(self.lamp.writes), 1)
            self.lamp.drop.clear()
            await self.next_frame()
        self.assertIs(worker, ctrl._task)
        self.assertTrue(ctrl.available)
        self.assertEqual([v.get('state') for v in self.lamp.writes], [True, None])
        self.assertEqual(tuple(self.lamp.writes[1]['elm']['steps'][1][1:4]), rainbow(-10, 8, 15)[0])
        self.assertIsNot(original, self.lamp.transports[-1])

    async def test_lost_confirmations_do_not_resend_activation_or_end_loop(self):
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        worker = ctrl._task
        self.lamp.drop.add('setPilot')
        with patch.object(connection, 'WRITE_TIMEOUT', .02), self.assertLogs(
                'wiz_unit.controller', 'WARNING') as log:
            await wait_for(lambda: len(self.lamp.writes) >= 6, 2.5)
            self.assertEqual(ctrl.loop_status, 'retrying')
            self.assertEqual(ctrl.loop_reason, 'write_timeout')
            self.lamp.drop.clear()
            await wait_for(lambda: ctrl.loop_status == 'running')
        self.assertEqual(len(log.output), 1)
        self.assertIs(worker, ctrl._task)
        self.assertTrue(ctrl.available)
        self.assertIsNone(ctrl.loop_reason)
        for i, msg in enumerate(self.lamp.writes):
            self.assertEqual(msg.get('state'), True if i == 0 else None)
            self.assertEqual(msg['sceneId'], 256)
            self.assertEqual(tuple(msg['elm']['steps'][1][1:4]), rainbow(-10*i,8,15)[0])

    async def test_unload_in_flight_cancels_retry_task(self):
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.drop.add('setPilot')
        await self.next_frame()
        task = ctrl._task
        await ctrl.close()
        await asyncio.sleep(0)
        self.assertTrue(task.done())
        self.assertTrue(all(t.closed for t in self.lamp.transports))
        self.assertFalse(any('udp_message_with_retry' in repr(t.get_coro()) for t in asyncio.all_tasks()))
        self.assertEqual(len(self.lamp.writes), 2)
        with self.assertRaises(DeviceError):
            await ctrl.start()

    async def test_stop_when_library_swallows_cancellation(self):
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        inside = asyncio.Event()

        async def stubborn_read(*, verify=False, timeout=None):
            inside.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return connection.State(True, 256)

        with patch.object(ctrl.link, 'read', stubborn_read):
            await asyncio.wait_for(inside.wait(), 1.2)
            await asyncio.wait_for(ctrl.stop(), 1.2)
        self.assertEqual(len(self.lamp.writes), 1)
        self.assertFalse(ctrl.running)
