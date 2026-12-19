"""Exercise continuous playback with a real WiZ library and a fake UDP peer."""
import asyncio
import json
import unittest
from unittest.mock import patch

from support import LocalTest, MAC, wait_for
from wiz_unit import connection, controller
from wiz_unit.connection import DeviceError, WriteTimeout
from wiz_unit.frames import FrameError, rainbow


class RetryTimingTests(unittest.TestCase):
    def test_retry_delays_are_bounded_and_never_shorten_a_slow_interval(self):
        self.assertEqual([controller._retry_delay(n, .5) for n in range(1, 8)],
                         [0, 0, 1, 2, 4, 8, 8])
        self.assertEqual(controller._retry_delay(3, 5), 5)
        self.assertEqual(controller._retry_delay(1000000, .25), 8)


class ContinuousWireTests(LocalTest):
    def quick_failures(self):
        # Compress the recovery delays, not the transport or the frame builder.
        self.enterContext(patch.object(controller, '_retry_delay', return_value=.035))
        self.enterContext(patch.object(controller, '_CONFIRM_AFTER', .025))
        self.enterContext(patch.object(connection, 'READ_TIMEOUT', .05))
        self.enterContext(patch.object(connection, 'WRITE_TIMEOUT', .04))

    def count(self, method):
        return sum(msg['method'] == method for msg in self.lamp.messages)

    async def test_many_invalid_status_reads_then_same_phase_and_live_settings(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        await self.next_frame()
        worker = ctrl._task
        start_count = self.count('getPilot')
        self.lamp.invalid_state = True
        events = []
        ctrl.listen(lambda: events.append(ctrl.loop_status))
        with self.assertLogs('wiz_unit.controller', 'WARNING') as logs:
            await wait_for(lambda: self.count('getPilot') >= start_count + 9, 2)
            self.assertEqual(events, ['retrying'])
            self.assertEqual(ctrl.loop_reason, 'read_failed')
            self.assertFalse(ctrl.available)
            self.assertTrue(ctrl.running)
            self.assertEqual(len(self.lamp.writes), 2)
            await ctrl.refresh()
            await ctrl.start(first_rgb=[14, 15, 16], first_brightness=60)
            await ctrl.set_appearance(master_brightness=50)
            await ctrl.turn_off_first()
            self.assertEqual(len(self.lamp.writes), 2)
            self.lamp.invalid_state = False
            await wait_for(lambda: ctrl.loop_status == 'running')
        self.assertEqual(len(logs.output), 1)
        self.assertIs(ctrl._task, worker)
        self.assertTrue(ctrl.available)
        self.assertEqual(events[-1], 'running')
        msg = self.lamp.writes[2]
        self.assertNotIn('state', msg)
        self.assertEqual(msg['elm']['steps'][0], [0] * 12 + [1])
        self.assertEqual(ctrl.appearance.first_rgb, (14, 15, 16))
        self.assertEqual([tuple(v[1:4]) for v in msg['elm']['steps'][1:]], rainbow(-20, 8, 15))
        self.assertEqual([v[7] for v in msg['elm']['steps'][1:]], [50]*7)
        await ctrl.turn_on_first()
        await self.next_frame()
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:8], [14, 15, 16, 0, 0, 0, 30])
        self.assertEqual(len([m for m in self.lamp.writes if 'state' in m]), 1)

    async def test_lost_start_ack_requires_on_and_slot_and_never_resends_power(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        self.lamp.drop.add('setPilot')
        await ctrl.start(interval=.25)
        self.assertTrue(ctrl.running)
        self.assertIsNone(ctrl.first_rgb_sample)
        self.assertEqual(len(self.lamp.writes), 1)
        self.assertEqual(self.lamp.messages[-1]['method'], 'getPilot')
        self.lamp.drop.clear()
        transitions = []
        ctrl.listen(lambda: transitions.append(ctrl.first_is_on))
        await wait_for(lambda: ctrl.first_is_on is True)
        self.assertEqual(transitions, [True])
        self.assertEqual([m.get('state') for m in self.lamp.writes], [True, None])

    async def test_lost_start_ack_without_proof_has_no_background_writer(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        self.lamp.report_scene = False
        self.lamp.drop.add('setPilot')
        with self.assertRaises(WriteTimeout):
            await ctrl.start(interval=.25)
        self.assertFalse(ctrl.running)
        self.assertEqual(ctrl.loop_reason, 'start_failed')
        self.assertEqual(len(self.lamp.writes), 1)
        self.lamp.drop.clear()
        self.lamp.report_scene = True
        await ctrl.refresh()
        self.assertFalse(ctrl.running)
        self.assertEqual(len(self.lamp.writes), 1)

    async def test_failed_socket_reopens_and_late_datagram_cannot_supply_next_read(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        first = self.lamp.transports[-1]
        self.lamp.drop.add('getPilot')
        await wait_for(lambda: self.lamp.messages[-1]['method'] == 'getPilot')
        first.protocol.error_received(OSError('offline'))
        await wait_for(lambda: first.closed)
        await wait_for(lambda: len(self.lamp.transports) >= 2)
        # The old socket must have no access to the current response future.
        self.lamp.state = False
        first.protocol.datagram_received(json.dumps({
            'method': 'getPilot', 'result': {'state': True, 'mac': MAC, 'sceneId': 256}
        }).encode(), first.addr)
        self.lamp.drop.clear()
        await wait_for(lambda: not ctrl.running)
        self.assertEqual(ctrl.loop_reason, 'external_off')
        self.assertFalse(ctrl.on)
        self.assertEqual(len(self.lamp.writes), 1)

    async def test_after_wifi_loss_never_write_to_a_reassigned_ip(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.drop.add('getPilot')
        with self.assertLogs('wiz_unit.controller', 'WARNING'):
            await wait_for(lambda: ctrl.loop_status == 'retrying')
            self.lamp.mac = '02bb11223344'
            self.lamp.report_mac = False
            self.lamp.drop.clear()
            await wait_for(lambda: not ctrl.running)
        self.assertFalse(ctrl.available)
        self.assertEqual(ctrl.loop_reason, 'wrong_device')
        self.assertEqual(self.lamp.messages[-1]['method'], 'getSystemConfig')
        self.assertEqual(len(self.lamp.writes), 1)

    async def test_confirm_foreign_scene_after_lost_reads(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        await self.next_frame()
        self.lamp.drop.add('getPilot')
        with self.assertLogs('wiz_unit.controller', 'WARNING'):
            await wait_for(lambda: ctrl.loop_status == 'retrying')
            self.lamp.scene = 0
            self.lamp.drop.clear()
            await wait_for(lambda: not ctrl.running)
        self.assertEqual(len(self.lamp.writes), 2)
        self.assertTrue(ctrl.available)
        self.assertEqual(ctrl.loop_reason, 'external_scene')
        self.assertIsNone(ctrl.first_is_on)
        self.lamp.scene = 256
        await ctrl.refresh()
        self.assertFalse(ctrl.running)

    async def test_single_false_off_or_scene_result_does_not_kill_animation(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        await self.next_frame()
        worker = ctrl._task
        for field, value in [('state',False), ('sceneId',0), ('sceneId',42)]:
            before=len(self.lamp.writes)
            previous = len(self.lamp.messages)
            old = self.lamp.handle
            used = False
            def glitch(request):
                nonlocal used
                reply=old(request)
                if request['method']=='getPilot' and not used:
                    reply['result'][field]=value
                    used=True
                return reply
            with patch.object(self.lamp,'handle',glitch):
                await self.next_frame()
            self.assertTrue(used)
            self.assertIs(ctrl._task,worker)
            self.assertEqual(len(self.lamp.writes),before+1)
            self.assertEqual([m['method'] for m in self.lamp.messages[previous:]],
                             ['getPilot','getPilot','setPilot'])
            self.assertNotIn('state',self.lamp.writes[-1])
            self.assertEqual(tuple(self.lamp.writes[-1]['elm']['steps'][1][1:4]),
                             rainbow(-10*before,8,15)[0])

    async def test_real_foreign_scene_even_before_first_followup(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.scene = 42
        await wait_for(lambda: not ctrl.running)
        self.assertEqual(ctrl.loop_reason,'external_scene')
        self.assertEqual(len(self.lamp.writes), 1)
        self.assertEqual([m['method'] for m in self.lamp.messages[-2:]], ['getPilot','getPilot'])

    async def test_missing_scene_and_zero_only_reports_are_supported(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        old = self.lamp.handle
        def no_slot(request):
            reply=old(request)
            if request['method']=='getPilot' and reply:
                reply['result']['sceneId']=0
            return reply
        with patch.object(self.lamp,'handle',no_slot):
            await ctrl.start(interval=.25)
            await self.next_frame()
            self.lamp.drop.add('getPilot')
            await wait_for(lambda:self.lamp.transports[0].closed)
            self.lamp.drop.clear()
            await self.next_frame()
        self.assertTrue(ctrl.running)
        self.assertEqual([m.get('sceneId') for m in self.lamp.writes], [256]*3)

    async def test_frame_validation_failure_is_terminal(self):
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        with patch.object(self.link,'write_colors',side_effect=FrameError('bad vector')), \
                self.assertLogs('wiz_unit.controller','ERROR'):
            await wait_for(lambda:not ctrl.running)
        self.assertEqual(ctrl.loop_reason,'invalid_frame')
        self.assertEqual(len(self.lamp.writes),1)

    async def test_pause_cancels_even_a_long_backoff(self):
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.invalid_state = True
        with patch.object(controller,'_retry_delay',return_value=60) as delayed:
            await wait_for(lambda: delayed.called)
            worker=ctrl._task
            await asyncio.wait_for(ctrl.stop(),.5)
            self.assertTrue(worker.done())
        self.lamp.invalid_state=False
        await ctrl.refresh()
        self.assertEqual(ctrl.loop_reason,'paused')
        self.assertEqual(ctrl.loop_status,'idle')
        self.assertEqual(len(self.lamp.writes),1)

    async def test_static_pattern_cancels_recovery_and_stays_static(self):
        self.quick_failures()
        ctrl=await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.invalid_state=True
        with self.assertLogs('wiz_unit.controller','WARNING'):
            await wait_for(lambda:ctrl.loop_status=='retrying')
            worker=ctrl._task
            self.lamp.invalid_state=False
            await ctrl.set_segments([[13,27,31]]*7)
        self.assertTrue(worker.done())
        self.assertEqual(ctrl.loop_reason,'static')
        self.assertFalse(ctrl.running)
        self.assertTrue(ctrl.on)
        await asyncio.sleep(.12)
        self.assertEqual(len(self.lamp.writes),2)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][1][1:4],[13,27,31])

    async def test_power_off_during_recovery_is_final(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.invalid_state=True
        with self.assertLogs('wiz_unit.controller','WARNING'):
            await wait_for(lambda:ctrl.loop_status=='retrying')
            worker=ctrl._task
            self.lamp.invalid_state=False
            await ctrl.turn_off()
        self.assertTrue(worker.done())
        self.assertFalse(ctrl.running)
        self.assertFalse(ctrl.on)
        self.assertEqual(ctrl.loop_reason,'turned_off')
        self.assertEqual(self.lamp.writes[-1],{'mac':MAC,'state':False})
        await asyncio.sleep(.12)
        self.assertEqual(len(self.lamp.writes),2)

    async def test_unload_cancels_recovery_without_new_transmissions(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.drop.add('getPilot')
        with self.assertLogs('wiz_unit.controller','WARNING'):
            await wait_for(lambda:ctrl.loop_status=='retrying')
            worker=ctrl._task
            await ctrl.close()
        self.assertTrue(worker.done())
        self.assertEqual(ctrl.loop_reason,'closed')
        self.lamp.drop.clear()
        before=len(self.lamp.messages)
        await asyncio.sleep(.12)
        self.assertEqual(len(self.lamp.messages),before)
        self.assertTrue(all(t.closed for t in self.lamp.transports))
        self.assertFalse(any('udp_message_with_retry' in repr(t.get_coro())
                             for t in asyncio.all_tasks()))

    async def test_unreachable_off_request_cancels_job_without_deferred_power(self):
        self.quick_failures()
        ctrl = await self.make_controller()
        await ctrl.start(interval=.25)
        self.lamp.drop.add('getPilot')
        with self.assertLogs('wiz_unit.controller', 'WARNING'):
            await wait_for(lambda: ctrl.loop_status == 'retrying')
        with self.assertRaises(DeviceError):
            await ctrl.turn_off()
        self.assertFalse(ctrl.running)
        self.assertFalse(ctrl.available)
        self.lamp.drop.clear()
        await ctrl.refresh()
        self.assertTrue(ctrl.available)
        self.assertTrue(ctrl.on)  # Power-off could not reach the light.
        await asyncio.sleep(.12)
        self.assertFalse(ctrl.running)
        self.assertEqual(len(self.lamp.writes), 1)

    async def test_multiple_wraps_do_not_restart_worker_or_publish_each_frame(self):
        ctrl = await self.make_controller()
        done = asyncio.Event()
        frames = 36 * 5
        async def advance(_previous):
            if len(self.lamp.writes) == frames:
                done.set()
                await asyncio.Event().wait()
            await asyncio.sleep(0)
        ctrl._wait_next = advance
        updates = []
        ctrl.listen(lambda: updates.append(ctrl.loop_status))
        await ctrl.start()
        worker = ctrl._task
        await asyncio.wait_for(done.wait(), 10)
        self.assertIs(ctrl._task, worker)
        self.assertTrue(ctrl.running)
        self.assertEqual(updates, ['running'])
        self.assertEqual(len(self.lamp.writes), frames)
        frames_sent = [x['elm']['steps'] for x in self.lamp.writes]
        self.assertEqual(frames_sent, frames_sent[:36] * 5)
        self.assertEqual({x['sceneId'] for x in self.lamp.writes}, {256})
        self.assertEqual([x.get('state') for x in self.lamp.writes], [True]+[None]*(frames-1))
        await ctrl.stop()
        self.assertEqual(updates, ['running', 'idle'])
