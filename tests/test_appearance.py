"""Test modes and brightness using the real library with a simulated transport."""
import asyncio
from copy import deepcopy
import unittest

from support import MAC, LocalTest, const, profiles
from wiz_unit.appearance import Appearance
from wiz_unit.frames import FrameError, make_frame, rainbow, validate_write


class ColorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = profiles.load_profile(const.DEFAULT_SHA)

    def test_defaults_are_unchanged(self):
        ap = Appearance.from_options(None)
        self.assertEqual(ap.levels, (100,100))
        self.assertEqual(ap.whites, (255,10))
        self.assertEqual(ap.fixed_rgb,(0,0,0))
        self.assertEqual(ap.first_mode,'white')
        self.assertEqual(ap,Appearance.from_options(ap.as_dict()))

    def test_master_is_non_destructive(self):
        ap = Appearance(first_brightness=55,rest_brightness=85)
        for pct in range(1,101):
            scaled = ap.updated({'master_brightness':pct})
            self.assertEqual((scaled.first_brightness, scaled.rest_brightness),(55,85))
            for nominal,value in zip((55,85),scaled.levels):
                self.assertLessEqual(abs(nominal*pct-value*100),50)
        self.assertEqual(ap.updated({'master_brightness':50}).levels,(28,43))
        self.assertEqual(ap.updated({'first_brightness':0,'rest_brightness':0}).levels,(0,0))

    def test_stored_color_and_white_are_independent(self):
        ap=Appearance().updated({'first_rgb':[11,22,33]})
        self.assertEqual(ap.first_mode,'rgb')
        white=ap.updated({'white_1':180.0, 'white_2':33.0})
        self.assertEqual(white.whites,(180,33))
        rgb=white.updated({'first_mode':'rgb'})
        self.assertEqual(rgb.fixed_rgb,(11,22,33))
        self.assertEqual(rgb.whites,(0,0))
        self.assertEqual(rgb.updated({'first_mode':'white'}),white)

    def test_validate_user_input(self):
        for bad in [{'first_mode':'bad'}, {'first_rgb':[0,1,False]}, {'white_1':-1},
                    {'white_2':256}, {'first_brightness':False}, {'first_brightness':-1},
                    {'rest_brightness':100.5}, {'master_brightness':0}, {'master_brightness':101},
                    {'first_rgb':[1,2]}, {'first_rgb':[255,255,256]}, {'sceneId':256}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Appearance().updated(bad)

    def test_all_sizes_modes_and_guard(self):
        for n in range(2,13):
            for mode in ('white','rgb','gradient','rgbww'):
                ap=Appearance(first_mode=mode,first_rgb=(10,20,30),white_1=150,white_2=20,
                              first_brightness=60,rest_brightness=100,master_brightness=50)
                colors=rainbow(0,n,15,include_first=ap.include_first)
                msg=make_frame(self.lib,MAC,colors,activate=False,appearance=ap)
                p=msg['params'];rows=p['elm']['steps']
                self.assertEqual(p['sceneId'],256)
                self.assertNotIn('state',p)
                self.assertEqual(len(rows),n)
                self.assertTrue(all(len(r)==13 and r[-1]==1 for r in rows))
                self.assertEqual([row[7] for row in rows],[30]+[50]*(n-1))
                self.assertEqual(rows[0][1:6],{'white':[0,0,0,150,20],'rgb':[10,20,30,0,0],
                                  'gradient':[255,0,0,0,0],'rgbww':[10,20,30,150,20]}[mode])
                self.assertTrue(all(r[4:7]==[0,0,0] for r in rows[1:]))
                for idx,col,val in [(0,7,31),(1,7,101),(1,4,10),(0,5,12),(0,8,1)]:
                    bad=deepcopy(msg);bad['params']['elm']['steps'][idx][col]=val
                    with self.assertRaises(FrameError):
                        validate_write(bad,MAC,n,ap)


class ColorWireTests(LocalTest):
    async def test_rgb_first_changes_live_without_restarting(self):
        ctrl=await self.make_controller()
        await ctrl.start(interval=.25,first_rgb=[10,20,30],first_brightness=60,rest_brightness=100,
                         master_brightness=50)
        task=ctrl._task
        self.assertEqual(self.lamp.writes[0]['elm']['steps'][0], [0,10,20,30,0,0,0,30,0,0,0,0,1])
        await ctrl.set_appearance(first_mode='gradient', rest_brightness=80)
        await self.next_frame()
        row=self.lamp.writes[-1]['elm']['steps']
        self.assertNotIn('state',self.lamp.writes[-1])
        self.assertEqual([v[7] for v in row],[30]+[40]*7)
        self.assertEqual([tuple(v[1:4]) for v in row[1:]],rainbow(-10,8,15))
        self.assertEqual(tuple(row[0][1:4]),rainbow(-25,8,15)[0])
        await ctrl.set_appearance(first_mode='white',white_1=123,white_2=7,first_brightness=10)
        await self.next_frame()
        self.assertIs(ctrl._task,task)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0], [0,0,0,0,123,7,0,5,0,0,0,0,1])
        self.assertEqual(len(self.lamp.writes),3)

    async def test_rainbow_starts_at_one(self):
        ctrl=await self.make_controller()
        await ctrl.start(first_mode='gradient',interval=.25,first_brightness=0,rest_brightness=20)
        for offset in (0,-10):
            if offset:
                await self.next_frame()
            rows=self.lamp.writes[-1]['elm']['steps']
            self.assertEqual([tuple(v[1:4]) for v in rows],rainbow(offset,8,15,include_first=True))
            self.assertEqual([v[7] for v in rows],[0]+[20]*7)

    async def test_all_static_colors_restorable(self):
        ctrl=await self.make_controller()
        original=[[n,12,17] for n in range(8)]
        await ctrl.set_segments(original, first_mode='gradient')
        await ctrl.set_appearance(first_mode='white')
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0],list(const.FIXED_WHITE))
        await ctrl.set_appearance(first_mode='gradient',master_brightness=35)
        rows=self.lamp.writes[-1]['elm']['steps']
        self.assertEqual([v[1:4] for v in rows],original)
        self.assertEqual([v[7] for v in rows],[35]*8)
        self.assertFalse(ctrl.running)
        self.assertEqual([p.get('state') for p in self.lamp.writes],[True,None,None])

    async def test_static_seven_and_switch(self):
        ctrl=await self.make_controller()
        await ctrl.set_segments([[17,51,80]]*7,first_rgb=[1,2,3])
        await ctrl.set_appearance(first_mode='gradient')
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:4],[17,51,80])
        await ctrl.set_appearance(first_mode='rgb',first_brightness=0, rest_brightness=50)
        rows=self.lamp.writes[-1]['elm']['steps']
        self.assertEqual(rows[0][1:8],[1,2,3,0,0,0,0])
        self.assertEqual(rows[1][7],50)

    async def test_paused_gradient_dim_and_reset(self):
        ctrl=await self.make_controller()
        await ctrl.start(first_brightness=60,rest_brightness=85)
        await ctrl.stop()
        before=self.lamp.writes[0]['elm']['steps']
        for val in [50,25,100]:
            await ctrl.set_appearance(master_brightness=val)
            self.assertNotIn('state',self.lamp.writes[-1])
            self.assertFalse(ctrl.running)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'],before)
        self.assertEqual(len(self.lamp.writes),4)

    async def test_off_or_foreign_scene_cannot_be_overwritten(self):
        ctrl=await self.make_controller()
        await ctrl.set_appearance(first_rgb=[200,55,0],master_brightness=50)
        self.assertFalse(self.lamp.writes)
        await ctrl.set_segments([[255,0,0]]*7)
        self.lamp.state=False
        await ctrl.set_appearance(master_brightness=60)
        self.assertFalse(ctrl.on)
        self.assertEqual(len(self.lamp.writes),1)
        await ctrl.set_segments([[0,255,0]]*7)
        self.lamp.scene=0
        await ctrl.set_appearance(first_mode='white')
        self.assertEqual(len(self.lamp.writes),2)
        self.lamp.scene=256
        await ctrl.set_appearance(rest_brightness=0)
        self.assertEqual(len(self.lamp.writes),2)

    async def test_failure_before_any_mutation(self):
        ctrl=await self.make_controller()
        await ctrl.start(interval=5)
        with self.assertRaises(ValueError):
            await ctrl.start(speed=15,first_mode='rgb', first_rgb=[1,2,-1])
        with self.assertRaises(ValueError):
            await ctrl.set_segments([[0,0,0]]*7,first_mode='gradient')
        with self.assertRaises(ValueError):
            await ctrl.set_appearance(master_brightness=40,rest_brightness=-1)
        self.assertTrue(ctrl.running)
        self.assertEqual(ctrl.values['speed'],10)
        self.assertEqual(ctrl.appearance,Appearance())
        self.assertEqual(len(self.lamp.writes),1)

    async def test_concurrent_sliders_no_lost_update(self):
        ctrl=await self.make_controller()
        await ctrl.set_segments([[20,50,80]]*7)
        await asyncio.gather(ctrl.set_appearance(first_brightness=70), ctrl.set_appearance(rest_brightness=50),
                             ctrl.set_appearance(master_brightness=40))
        self.assertEqual(ctrl.appearance.levels,(28,20))
        self.assertEqual([v[7] for v in self.lamp.writes[-1]['elm']['steps']],[28]+[20]*7)
        before=len(self.lamp.writes)
        await ctrl.set_appearance(master_brightness=40)
        self.assertEqual(len(self.lamp.writes),before)

    async def test_entire_reference_cycle_including_controller(self):
        import hashlib
        import json
        from unittest.mock import patch
        ctrl=await self.make_controller()
        end=asyncio.Event()
        async def tick(_previous):
            if len(self.lamp.writes)>=36:
                end.set()
                await asyncio.Event().wait()
            await asyncio.sleep(0)
        with patch.object(ctrl,'_wait_next',tick):
            await ctrl.start()
            await asyncio.wait_for(end.wait(), 3)
            await ctrl.stop()
        frames=[p['elm']['steps'] for p in self.lamp.writes]
        digest=hashlib.sha256(json.dumps(frames,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(digest,'f9adb508b1118189c098a4229eb4ce8e5fceb62a012d867ea39e8e441d1dca04')
        self.assertEqual([x.get('state') for x in self.lamp.writes],[True]+[None]*35)
        self.assertEqual({x['sceneId'] for x in self.lamp.writes},{256})

    async def test_inactive_picker_only_saves_color(self):
        ctrl=await self.make_controller()
        await ctrl.set_segments([[9,8,7]]*7)
        previous=len(self.lamp.messages)
        await ctrl.set_appearance(first_mode='white',first_rgb=[17,64,191])
        self.assertEqual(len(self.lamp.messages),previous)
        self.assertEqual(ctrl.appearance.first_rgb,(17,64,191))
        await ctrl.set_appearance(first_mode='rgb')
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:6],[17,64,191,0,0])
        self.assertEqual(len(self.lamp.writes),2)
