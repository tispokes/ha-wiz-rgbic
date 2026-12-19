"""Test native color modes, independent power control, and protection of external scenes."""
import asyncio
from copy import deepcopy
import json
import unittest

from support import MAC, LocalTest, const, profiles
from wiz_unit.appearance import Appearance, brightness_pct
from wiz_unit.connection import WrongDevice
from wiz_unit.frames import FrameError, make_frame, validate_write


class FirstColorTests(unittest.TestCase):
    def test_all_ha_levels_and_zero_memory(self):
        for number in range(1,256):
            pct = brightness_pct(number)
            self.assertLessEqual(abs(number-pct*2.55), 1.56)
            self.assertTrue(1 <= pct <= 100)
        for level in range(1,101):
            before = Appearance(first_brightness=level, rest_brightness=79, master_brightness=55)
            dark = before.updated({'first_brightness':0})
            self.assertEqual(dark.last_first_brightness,level)
            restored = Appearance.from_options(json.loads(json.dumps(dark.as_dict())))
            self.assertEqual(restored.first_light_on(),before)
        self.assertEqual(Appearance.from_options({'first_brightness':0}).first_light_on().first_brightness,100)

    def test_temperature_scale_monotonic_and_persistent(self):
        for order in const.WHITE_ORDERS:
            ap = Appearance(white_order=order, first_rgb=(12,20,75), first_brightness=34)
            last_cold = 0
            for k in range(const.MIN_KELVIN,const.MAX_KELVIN+1):
                result = ap.first_light_on(color_temp_kelvin=k)
                self.assertEqual(result.color_temp_kelvin,k)
                self.assertEqual(result.fixed_rgb,(0,0,0))
                self.assertEqual(result.first_rgb,(12,20,75))
                self.assertEqual(result.first_brightness,34)
                self.assertEqual(sum(result.ha_whites),255)
                self.assertGreaterEqual(result.cold_white,last_cold)
                last_cold = result.cold_white
                if not k % 47:
                    self.assertEqual(Appearance.from_options(result.as_dict()),result)
                    raw = result.as_dict()
                    del raw['requested_kelvin']
                    self.assertLessEqual(abs(Appearance.from_options(raw).color_temp_kelvin-k),9)
            self.assertEqual(ap.first_light_on(color_temp_kelvin=const.MIN_KELVIN).ha_whites,(0,255))
            self.assertEqual(ap.first_light_on(color_temp_kelvin=const.MAX_KELVIN).ha_whites,(255,0))

    def test_mapping_relabels_raw_values_without_altering_them(self):
        ap = Appearance().first_light_on(color_temp_kelvin=3100)
        swapped = ap.updated({'white_order':'cold_warm'})
        self.assertEqual(swapped.whites,ap.whites)
        self.assertEqual(swapped.ha_whites,ap.ha_whites[::-1])
        self.assertIsNone(swapped.requested_kelvin)
        self.assertNotEqual(swapped.color_temp_kelvin,3100)
        selected = ap.updated({'white_2':0})
        self.assertEqual(selected.color_temp_kelvin,const.MIN_KELVIN)
        reset = swapped.updated({'white_1':255,'white_2':10})
        self.assertEqual(reset.whites,(255,10))
        self.assertEqual(reset.ha_whites,(255,10))

    def test_no_implicit_mix_or_hidden_rgb(self):
        ap = Appearance(first_mode='rgb',first_rgb=(12,23,34))
        self.assertEqual(ap.ha_whites,(0,0))
        self.assertEqual(ap.with_white_channel('warm_white',0),ap)
        added = ap.with_white_channel('cold_white',25)
        self.assertEqual(added.ha_whites,(25,0))
        self.assertEqual(added.fixed_rgb,(12,23,34))
        self.assertEqual(added.first_mode,'rgbww')
        back = added.first_light_on(rgb_color=(50,51,52))
        self.assertEqual(back.whites,(0,0))
        self.assertEqual(back.updated({'first_mode':'white'}).ha_whites,(25,0))
        solo = ap.updated({'first_mode':'gradient'}).with_white_channel('warm_white',100)
        self.assertEqual(solo.fixed_rgb,(0,0,0))
        self.assertEqual(solo.ha_whites,(0,100))
        self.assertEqual(solo.first_mode,'white')
        self.assertIsNone(solo.with_white_channel('warm_white',0).color_temp_kelvin)

    def test_input_validation_for_mix_and_internal_values(self):
        for val in [(1,2,3,4), (1,2,3,4,5,6), (1,2,3,4,256), (0,0,5,False,1),
                    [10.5,20,30,40,50], 'white', [1,2,3,-1,4]]:
            with self.subTest(val=val), self.assertRaises(ValueError):
                Appearance().first_light_on(rgbww_color=val)
        for val in [const.MIN_KELVIN-1, const.MAX_KELVIN+1, 3200.5, '3000', True]:
            with self.assertRaises(ValueError):
                Appearance().first_light_on(color_temp_kelvin=val)
        for bad in [{'white_order':'rgb'}, {'requested_kelvin':-1}, {'last_first_brightness':0}]:
            with self.assertRaises(ValueError):
                Appearance.from_options(bad)
        for bad in [{'requested_kelvin':3000},{'last_first_brightness':85}]:
            with self.assertRaises(ValueError):
                Appearance().updated(bad)
        with self.assertRaises(ValueError):
            Appearance().with_white_channel('rest_brightness',65)

    def test_mixed_frame_guard_rejects_mutated_fields(self):
        lib = profiles.load_profile(const.DEFAULT_SHA)
        ap = Appearance().first_light_on(rgbww_color=[12,34,56,78,90])
        msg = make_frame(lib,MAC,[(11,12,13)]*7,activate=False,appearance=ap)
        self.assertEqual(msg['params']['elm']['steps'][0][1:6],[12,34,56,90,78])
        for field,val in [('modifier',100.0),('support',17.0)]:
            bad=deepcopy(msg); bad['params']['elm'][field]=val
            with self.assertRaises(FrameError):
                validate_write(bad,MAC,8,ap)
        for i in range(13):
            bad=deepcopy(msg); bad['params']['elm']['steps'][0][i]+=1
            with self.assertRaises(FrameError):
                validate_write(bad,MAC,8,ap)
        for val in [256.0,const.SLOT+1,None,True,'256']:
            bad=deepcopy(msg); bad['params']['sceneId']=val
            with self.assertRaises(FrameError):
                validate_write(bad,MAC,8,ap)


class FirstWireTests(LocalTest):
    async def test_start_only_first_from_off_and_restore_rest_on_main_start(self):
        ctrl = await self.make_controller()
        await ctrl.set_appearance(first_brightness=55,rest_brightness=82,master_brightness=75)
        self.assertFalse(ctrl.first_is_on)
        self.assertEqual(self.lamp.writes,[])
        await ctrl.turn_on_first()
        self.assertTrue(ctrl.on and ctrl.solo and ctrl.first_is_on)
        self.assertFalse(ctrl.running)
        self.assertEqual(ctrl.appearance.levels,(41,62))
        self.assertEqual(ctrl.effective_levels,(41,0))
        await ctrl.set_white_channel('cold_white',35)
        before = len(self.lamp.messages)
        await ctrl.set_appearance(rest_brightness=80)
        self.assertEqual(len(self.lamp.messages),before)
        await ctrl.turn_off_first()
        self.assertFalse(ctrl.first_is_on)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'], [[0] * 12 + [1]] * 8)
        self.assertTrue(self.lamp.state)
        nr = len(self.lamp.writes)
        await ctrl.turn_off_first()
        self.assertEqual(len(self.lamp.writes),nr)
        await ctrl.turn_on_first()
        self.assertEqual(ctrl.appearance.first_brightness,55)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:8],[0,0,0,255,35,0,41])
        for idx,msg in enumerate(self.lamp.writes):
            self.assertEqual(msg.get('state'),True if idx==0 else None)
            self.assertEqual(msg['sceneId'],256)
            self.assertEqual(msg['elm']['steps'][1:],[[0]*12+[1]]*7)
        await ctrl.start()
        self.assertFalse(ctrl.solo)
        self.assertTrue(ctrl.running)
        self.assertEqual(ctrl.effective_levels,(41,60))
        self.assertEqual([v[7] for v in self.lamp.writes[-1]['elm']['steps']],[41]+[60]*7)
        await ctrl.turn_off()
        self.assertFalse(ctrl.first_is_on)
        self.assertFalse(self.lamp.state)
        await ctrl.turn_on_first(rgb_color=(1,2,3))
        self.assertTrue(ctrl.solo)
        await ctrl.set_segments([[15,35,70]]*7)
        self.assertFalse(ctrl.solo)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][1][7],60)

    async def test_unknown_active_picture_is_not_guessed(self):
        self.lamp.state = True
        self.lamp.scene = 256
        ctrl = await self.make_controller()
        self.assertIsNone(ctrl.first_is_on)
        self.assertIsNone(ctrl.first_rgb_sample)
        await ctrl.set_white_channel('cold_white',120)
        await ctrl.turn_off_first()
        with self.assertRaisesRegex(ValueError,'Hauptlicht'):
            await ctrl.turn_on_first(rgb_color=(255,0,0))
        self.assertEqual(self.lamp.writes,[])
        self.assertEqual(ctrl.appearance.cold_white,120)
        await ctrl.set_segments([[255,255,99]]*7)
        self.assertTrue(ctrl.first_is_on)
        notified = []
        ctrl.listen(lambda: notified.append(ctrl.first_is_on))
        self.lamp.scene=0
        await ctrl.refresh()
        self.assertEqual(notified,[None])
        with self.assertRaises(ValueError):
            await ctrl.turn_on_first(color_temp_kelvin=3400)
        self.assertTrue(ctrl.on)
        self.assertEqual(len(self.lamp.writes),1)

    async def test_external_switch_off_and_scene_change_before_picker_use(self):
        ctrl = await self.make_controller()
        await ctrl.set_segments([[42,17,2]]*7)
        self.lamp.state=False
        with self.assertRaisesRegex(ValueError,'ausgeschaltet'):
            await ctrl.turn_on_first(brightness=200)
        self.assertFalse(ctrl.on)
        self.assertFalse(self.lamp.state)
        await ctrl.set_white_channel('warm_white',101)
        await ctrl.set_appearance(first_mode='rgbww')
        self.assertEqual(len(self.lamp.writes),1)
        self.lamp.state=True
        self.lamp.scene=0
        with self.assertRaises(ValueError):
            await ctrl.turn_on_first(rgb_color=(0,40,190))
        self.assertEqual(len(self.lamp.writes),1)
        self.assertIsNone(ctrl.first_is_on)

    async def test_concurrent_white_sliders_keep_both_values_and_brightness(self):
        ctrl = await self.make_controller()
        await ctrl.set_segments([[15,70,32]]*7,first_rgb=[1,2,3])
        await asyncio.gather(ctrl.set_white_channel('warm_white',64),
                             ctrl.set_white_channel('cold_white',128),
                             ctrl.turn_on_first(brightness=102))
        data = self.lamp.writes[-1]['elm']['steps']
        self.assertEqual(data[0],[0,1,2,3,64,128,0,40,0,0,0,0,1])
        self.assertEqual(data[1:],self.lamp.writes[0]['elm']['steps'][1:])
        self.assertEqual(len(self.lamp.writes),4)
        self.assertFalse(ctrl.running)

    async def test_wrong_device_never_gets_an_activation(self):
        ctrl = await self.make_controller()
        self.lamp.mac='020000000099'
        with self.assertRaises(WrongDevice):
            await ctrl.turn_on_first()
        self.assertEqual(self.lamp.writes,[])
        self.assertFalse(ctrl.available)
