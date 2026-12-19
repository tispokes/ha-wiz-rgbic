"""Check the adapter contract with HA test doubles, not a running HA Core instance."""
from __future__ import annotations

import asyncio
from enum import IntFlag
from importlib import import_module
import sys
from types import ModuleType, SimpleNamespace as Obj
from unittest.mock import patch

from support import HOST, MAC, ROOT, LocalTest, const, wait_for


class Flow:
    def __init_subclass__(cls, **kwargs):
        cls.domain = kwargs.get('domain')

    def async_show_form(self, **kwargs):
        return kwargs

    def async_abort(self, **kwargs):
        return kwargs

    async def async_set_unique_id(self, mac):
        self.unique_id = mac

    def _abort_if_unique_id_configured(self):
        pass

    def _get_reconfigure_entry(self):
        return self.config_entry

    def _abort_if_unique_id_mismatch(self):
        assert self.unique_id == self.config_entry.unique_id

    def async_update_and_abort(self, entry, *, data_updates):
        return data_updates

    def async_update_reload_and_abort(self, entry, *, data_updates):
        return data_updates

    def async_create_entry(self, **kwargs):
        return kwargs

    def add_suggested_values_to_schema(self, schema, values):
        return schema


class Entity:
    last = None
    writes = 0

    async def async_added_to_hass(self):
        self.remove = []

    async def async_will_remove_from_hass(self):
        for callback in self.remove:
            callback()

    def async_on_remove(self, callback):
        self.remove.append(callback)

    def async_write_ha_state(self):
        self.writes += 1

    async def async_get_last_number_data(self):
        return self.last


class Feature(IntFlag):
    EFFECT = 4


class HAError(Exception):
    pass


class ValidationError(HAError):
    pass


class NotReady(HAError):
    pass


def doubles(*, modern):
    modules = {}

    def mod(path, **attrs):
        module = modules[path] = ModuleType(path)
        module.__dict__.update(attrs)
        parent, _, key = path.rpartition('.')
        if parent:
            setattr(modules[parent], key, module)
        return module

    mod('homeassistant')
    mod('homeassistant.config_entries', ConfigEntry=Obj, ConfigFlow=Flow, OptionsFlow=Flow)
    mod('homeassistant.const', CONF_HOST='host', EVENT_HOMEASSISTANT_STOP='stop',
        Platform=Obj(LIGHT='light', NUMBER='number', SELECT='select'))
    mod('homeassistant.core', HomeAssistant=Obj, callback=lambda fn: fn)
    mod('homeassistant.exceptions', ConfigEntryError=HAError, ConfigEntryNotReady=NotReady,
        HomeAssistantError=HAError, ServiceValidationError=ValidationError)
    mod('homeassistant.helpers')
    cv = mod('homeassistant.helpers.config_validation', config_entry_only_config_schema=lambda key:key)
    mod('homeassistant.helpers.device_registry', DeviceInfo=dict)
    mod('homeassistant.helpers.selector', NumberSelector=lambda cfg:cfg, NumberSelectorConfig=dict,
        NumberSelectorMode=Obj(BOX='box',SLIDER='slider'), ColorRGBSelector=lambda:'color_rgb',
        SelectSelector=lambda cfg:cfg, SelectSelectorConfig=dict, SelectSelectorMode=Obj(DROPDOWN='dropdown'))

    def register(hass, domain, name, *, entity_domain, schema, func, required_features=None):
        assert domain == 'wiz_segments' and entity_domain == 'light'
        assert name not in hass.actions
        hass.actions[name] = (schema,func)
        hass.action_features[name] = list(required_features or ())

    mod('homeassistant.helpers.service', async_register_platform_entity_service=register)
    mod('homeassistant.components')
    mod('homeassistant.components.light', LightEntity=Entity, LightEntityFeature=Feature,
        ColorMode=Obj(ONOFF='onoff', BRIGHTNESS='brightness', RGB='rgb', RGBWW='rgbww',
                      COLOR_TEMP='color_temp'))
    mod('homeassistant.components.select', SelectEntity=Entity)
    mod('homeassistant.components.number', NumberMode=Obj(SLIDER='slider'), RestoreNumber=Entity)
    # Check field names and methods without emulating Home Assistant's schema engine.
    vol = mod('probatio' if modern else 'voluptuous', Required=lambda key,**kw:key,
              Optional=lambda key:key, All=lambda *a:a, Any=lambda *a:a, Range=dict,
              Schema=lambda d:d, In=lambda d:d)
    if modern:
        cv.probatio = vol
    return modules


class HAContract(LocalTest):
    modern = True

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.enterContext(patch.dict(sys.modules, doubles(modern=self.modern)))
        self.enterContext(patch.object(sys, 'path', [str(ROOT), *sys.path]))
        self.integration = import_module('custom_components.wiz_segments')
        self.flow_mod = import_module('custom_components.wiz_segments.config_flow')
        self.entities = []
        self.unload = []

        async def setup(entry, platforms):
            for name in platforms:
                platform = import_module('custom_components.wiz_segments.'+name)
                await platform.async_setup_entry(self.hass, entry, self.entities.extend)
            for entity in self.entities:
                if getattr(entity, '_key', None) == 'speed':
                    entity.last = Obj(native_value=12)
                await entity.async_added_to_hass()

        async def unload(entry, platforms):
            for entity in self.entities:
                await entity.async_will_remove_from_hass()
            return True

        def listen(name, func):
            self.shutdown = func
            return lambda: None

        def spawn(hass, coro, name, *, eager_start=True):
            return asyncio.create_task(coro, name=name)

        self.changes = []
        self.reloads = []
        self.events = []
        listeners = []

        def add_listener(cb):
            listeners.append(cb)
            return lambda: listeners.remove(cb)

        def update(entry, *, options):
            if entry.options == options:
                return False
            self.changes.append(options)
            entry.options = options
            for callback in listeners:
                self.events.append(asyncio.create_task(callback(self.hass, entry)))
            return True

        async def reload_entry(entry_id):
            self.reloads.append(entry_id)
            return True

        self.hass = Obj(actions={}, action_features={}, async_add_executor_job=asyncio.to_thread,
                        bus=Obj(async_listen_once=listen),
                        config_entries=Obj(async_forward_entry_setups=setup,
                                           async_reload=reload_entry, async_update_entry=update,
                                           async_unload_platforms=unload))
        self.entry = Obj(data={'host':HOST}, unique_id=MAC, entry_id='test',
                         add_update_listener=add_listener, update_listeners=listeners,
                         options={'segment_count':8, 'profile':const.DEFAULT_SHA},
                         async_create_background_task=spawn, async_on_unload=self.unload.append)
        self.assertTrue(await self.integration.async_setup(self.hass, {}))

    async def flush_updates(self):
        while self.events:
            batch, self.events = self.events, []
            await asyncio.gather(*batch)

    async def test_startup_services_restore_and_unload(self):
        self.assertTrue(await self.integration.async_setup_entry(self.hass,self.entry))
        self.addAsyncCleanup(self.entry.runtime_data.close)
        self.assertEqual(len(self.entities), 11)
        light, segment, speed, spacing, interval = self.entities[:5]
        self.assertEqual([n._attr_native_value for n in self.entities[2:10]], [12, 15, .5, 100, 100, 100, 255, 10])
        self.assertFalse(light.is_on)
        self.assertEqual(light.effect,'off')
        self.assertEqual(light._attr_device_info['identifiers'], {('wiz_segments',MAC)})
        self.assertEqual(len(self.lamp.writes), 0)
        self.assertEqual(set(self.hass.actions), {'start_gradient','stop_gradient','set_segments','set_appearance'})
        for name, (_, method) in self.hass.actions.items():
            self.assertTrue(callable(getattr(light,method)))
            self.assertFalse(hasattr(segment,method))
            flags = self.hass.action_features[name]
            self.assertEqual(flags, [Feature.EFFECT])
            matches = [e for e in (light, segment) if any(
                e._attr_supported_features & f == f for f in flags)]
            self.assertEqual(matches, [light])
        await light.async_turn_on(effect='colorloop')
        self.assertTrue(light.is_on)
        self.assertEqual(light.effect,'colorloop')
        await light.async_start_gradient(speed=10, interval=.75)
        self.assertEqual((speed._attr_native_value,interval._attr_native_value), (10,.75))
        await spacing.async_set_native_value(20)
        self.assertEqual(self.entry.runtime_data.values['spacing'],20)
        with self.assertRaises(ValidationError):
            await light.async_set_segments([[0,0,255]])
        self.assertEqual(light.effect,'colorloop')
        await light.async_turn_on(effect='off')
        self.assertEqual(light.effect,'off')
        self.assertTrue(light.is_on)
        await light.async_set_segments([[5,6,7]]*7)
        await light.async_turn_off()
        self.assertFalse(light.is_on)
        await light.async_turn_on()
        before = len(self.lamp.writes)
        self.assertTrue(await self.integration.async_unload_entry(self.hass,self.entry))
        self.assertFalse(self.entry.runtime_data.running)
        self.assertTrue(all(t.closed for t in self.lamp.transports))
        self.assertEqual(len(self.lamp.writes),before)

    async def test_flow_and_options(self):
        flow = self.flow_mod.WizSegmentsConfigFlow()
        flow.hass = self.hass
        form = await flow.async_step_user()
        self.assertEqual(set(form['data_schema']),{'host','segment_count','profile'})
        self.assertIn(const.DEFAULT_SHA,form['data_schema']['profile'])
        data = {'host':HOST, 'segment_count':8.0, 'profile': const.DEFAULT_SHA}
        bad = await flow.async_step_user(dict(data, host='not-an-ip',segment_count=8.4))
        self.assertEqual(bad['errors'],{'host':'invalid_host','segment_count':'invalid_count'})
        self.assertEqual(self.lamp.messages,[])
        result = await flow.async_step_user(data)
        self.assertEqual(result['data'], {'host':HOST})
        self.assertEqual(result['options'],self.entry.options)
        self.assertEqual(flow.unique_id,MAC)
        self.assertEqual(self.lamp.writes,[])
        self.assertTrue(self.lamp.transports[-1].closed)
        options = flow.async_get_options_flow(self.entry)
        options.hass = self.hass
        options.config_entry = self.entry
        self.assertEqual((await options.async_step_init())['step_id'],'init')
        changed = await options.async_step_init({'segment_count':6, 'profile':const.DEFAULT_SHA})
        self.assertEqual(changed['data']['segment_count'],6)
        with self.assertLogs('custom_components.wiz_segments.config_flow','WARNING'):
            invalid = await options.async_step_init({'segment_count':8, 'profile':'0'*40})
        self.assertEqual(invalid['errors']['profile'],'bad_profile')
        flow.config_entry = self.entry
        self.lamp.mac='020000000099'
        refused = await flow.async_step_reconfigure({'host':HOST})
        self.assertEqual(refused['errors']['base'],'wrong_device')
        self.assertEqual(self.lamp.writes,[])

    async def test_setup_failure_closes_connection(self):
        self.lamp.invalid_state=True
        with self.assertRaises(NotReady):
            await self.integration.async_setup_entry(self.hass,self.entry)
        self.assertTrue(all(t.closed for t in self.lamp.transports))
        self.assertEqual(self.lamp.writes,[])

    async def test_shutdown_freezes(self):
        await self.integration.async_setup_entry(self.hass,self.entry)
        await self.entities[0].async_start_gradient()
        await self.shutdown(None)
        self.assertFalse(self.entry.runtime_data.running)
        self.assertTrue(all(t.closed for t in self.lamp.transports))
        self.assertEqual(len(self.lamp.writes),1)


    async def test_options_live_and_entry_upgrade(self):
        await self.integration.async_setup_entry(self.hass, self.entry)
        ctrl = self.entry.runtime_data
        self.addAsyncCleanup(ctrl.close)
        light, *_, mode = self.entities
        self.assertEqual(mode._attr_current_option, 'white')
        self.assertEqual(light.brightness, 255)
        self.assertEqual(self.lamp.writes, [])
        opt = self.flow_mod.WizSegmentsConfigFlow.async_get_options_flow(self.entry)
        opt.hass, opt.config_entry = self.hass, self.entry
        form = (await opt.async_step_init())['data_schema']
        self.assertEqual(form['first_rgb'], 'color_rgb')
        self.assertEqual(form['first_mode']['options'], ['white','rgb','gradient','rgbww'])
        self.assertEqual(form['white_order']['options'], ['warm_cold','cold_warm'])
        previous = dict(self.entry.options)
        bad = await opt.async_step_init(dict(previous, first_brightness=100.5))
        self.assertEqual(bad['errors'], {'base':'invalid_appearance'})
        await light.async_start_gradient(interval=.25)
        worker = ctrl._task
        data = dict(previous, first_mode='rgb', first_rgb=[21,45,122], first_brightness=40.0,
                    rest_brightness=90.0, master_brightness=50.0, white_1=128, white_2=99)
        result = await opt.async_step_init(data)
        self.hass.config_entries.async_update_entry(self.entry, options=result['data'])
        await self.flush_updates()
        self.assertIs(ctrl._task, worker)
        self.assertEqual(self.reloads, [])
        self.assertEqual(mode._attr_current_option, 'rgb')
        self.assertEqual([n._attr_native_value for n in self.entities[5:8]], [40,90,50])
        self.assertEqual(light.extra_state_attributes['effective_first_pct'],20)
        self.assertEqual(light.extra_state_attributes['effective_rest_pct'],45)
        await self.next_frame()
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:8],[21,45,122,0,0,0,20])
        self.assertEqual(len(self.changes),1)
        self.hass.config_entries.async_update_entry(self.entry,options=dict(self.entry.options,segment_count=9))
        await self.flush_updates()
        self.assertEqual(self.reloads,['test'])

    async def test_numbers_select_and_native_brightness(self):
        await self.integration.async_setup_entry(self.hass,self.entry)
        ctrl = self.entry.runtime_data
        self.addAsyncCleanup(ctrl.close)
        light, _, _, _, _, first, rest, master, _, _, mode = self.entities
        await first.async_set_native_value(60.0)
        await rest.async_set_native_value(80.0)
        await master.async_set_native_value(50.0)
        await mode.async_select_option('gradient')
        await self.flush_updates()
        self.assertEqual(self.lamp.writes,[])
        self.assertEqual(self.reloads,[])
        self.assertEqual(light.brightness,128)
        self.assertEqual(self.entry.options['appearance']['first_mode'],'gradient')
        await light.async_set_segments([[1,20,31]]*8)
        self.assertEqual([v[7] for v in self.lamp.writes[-1]['elm']['steps']], [30]+[40]*7)
        await light.async_turn_on(brightness=255)
        self.assertEqual(master._attr_native_value,100)
        self.assertFalse(ctrl.running)
        self.assertNotIn('state',self.lamp.writes[-1])
        self.assertEqual([v[7] for v in self.lamp.writes[-1]['elm']['steps']], [60]+[80]*7)
        await mode.async_select_option('white')
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:8], [0,0,0,255,10,0,60])
        await light.async_set_appearance(first_rgb=[4,5,6], first_brightness=0)
        await self.flush_updates()
        self.assertEqual(mode._attr_current_option,'rgb')
        self.assertEqual(first._attr_native_value,0)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0], [0] * 12 + [1])
        self.assertEqual(self.entry.options['appearance']['first_rgb'], [4, 5, 6])
        self.assertEqual(len(self.lamp.writes),4)
        with self.assertRaises(ValidationError):
            await rest.async_set_native_value(101)
        with self.assertRaises(ValidationError):
            await mode.async_select_option('no-such-mode')
        self.assertEqual(len(self.lamp.writes),4)
        await light.async_turn_on(brightness=0)
        self.assertFalse(self.lamp.state)

    async def test_new_settings_survive_restart_without_writes(self):
        await self.integration.async_setup_entry(self.hass,self.entry)
        await self.entities[0].async_set_appearance(first_rgb=[1,2,3], master_brightness=25,
                                                   first_brightness=20, rest_brightness=0)
        await self.flush_updates()
        await self.integration.async_unload_entry(self.hass,self.entry)
        for cancel in self.unload:
            cancel()
        self.unload.clear()
        self.entities.clear()
        await self.integration.async_setup_entry(self.hass,self.entry)
        ctrl = self.entry.runtime_data
        self.addAsyncCleanup(ctrl.close)
        self.assertEqual(ctrl.appearance.first_rgb,(1,2,3))
        self.assertEqual(ctrl.appearance.levels,(5,0))
        self.assertEqual(self.entities[-1]._attr_current_option,'rgb')
        self.assertEqual(self.lamp.writes,[])
        self.assertFalse(ctrl.running)


    async def ready(self):
        self.assertTrue(await self.integration.async_setup_entry(self.hass, self.entry))
        self.addAsyncCleanup(self.entry.runtime_data.close)
        self.addAsyncCleanup(self.flush_updates)
        self.ctrl = self.entry.runtime_data
        self.main, self.segment = self.entities[:2]
        self.mode = self.entities[-1]
        self.numbers = {e._key: e for e in self.entities if hasattr(e, '_key')}

    async def test_main_light_can_pause_a_recovering_worker(self):
        await self.ready()
        await self.main.async_start_gradient(interval=.25)
        worker = self.ctrl._task
        self.assertEqual(self.main.extra_state_attributes['colorloop_status'], 'running')
        self.lamp.invalid_state = True
        with self.assertLogs('custom_components.wiz_segments.controller', 'WARNING'):
            await wait_for(lambda: self.ctrl.loop_status == 'retrying', 2)
        self.assertEqual(self.main.extra_state_attributes['colorloop_reason'], 'read_failed')
        self.assertTrue(self.main.available)
        self.assertTrue(self.main.assumed_state)
        self.assertFalse(self.segment.available)
        self.assertEqual(self.main.effect, 'colorloop')
        await asyncio.wait_for(self.main.async_stop_gradient(), .5)
        self.assertTrue(worker.done())
        self.lamp.invalid_state = False
        await self.main.async_update()
        self.assertEqual(self.main.effect, 'off')
        self.assertFalse(self.main.assumed_state)
        self.assertTrue(self.main.available)
        self.assertEqual(self.main.extra_state_attributes['colorloop_status'], 'idle')
        self.assertEqual(self.main.extra_state_attributes['colorloop_reason'], 'paused')
        self.assertEqual(len(self.lamp.writes), 1)

    async def test_controller_recovers_from_rejected_frame_without_reload(self):
        await self.ready()
        await self.main.async_start_gradient(interval=.25)
        worker = self.ctrl._task
        self.lamp.reject.add('setPilot')
        with self.assertLogs('custom_components.wiz_segments.controller', 'WARNING'):
            await wait_for(lambda: self.ctrl.loop_status == 'retrying', 2)
        self.assertEqual(self.main.extra_state_attributes['colorloop_reason'], 'write_failed')
        self.assertEqual(len(self.lamp.writes),4)
        await self.numbers['first_brightness'].async_set_native_value(58)
        await self.main.async_start_gradient()
        await self.flush_updates()
        self.lamp.reject.clear()
        await wait_for(lambda: not self.main.assumed_state, 2.5)
        self.assertIs(worker,self.ctrl._task)
        self.assertEqual(self.main.extra_state_attributes['colorloop_status'], 'running')
        self.assertIsNone(self.main.extra_state_attributes['colorloop_reason'])
        self.assertTrue(self.segment.available)
        self.assertTrue(self.segment.is_on)
        self.assertEqual(self.reloads,[])
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][7],58)
        self.assertTrue(all('state' not in m for m in self.lamp.writes[1:]))

    async def test_segment_light_is_native_and_not_an_effect_target(self):
        await self.ready()
        first = self.segment
        self.assertEqual(first._attr_unique_id, MAC + '_segment_1')
        self.assertEqual(first._attr_translation_key, 'segment_1')
        self.assertEqual(first._attr_device_info, self.main._attr_device_info)
        self.assertEqual(len({e._attr_unique_id for e in self.entities}), 11)
        self.assertEqual(first._attr_supported_color_modes, {'rgb','rgbww','color_temp'})
        self.assertFalse(first._attr_supported_features & Feature.EFFECT)
        self.assertFalse(first._attr_should_poll)
        self.assertIsNone(first.color_mode)
        self.assertFalse(first.is_on)
        self.assertIsNone(first.brightness)
        self.assertIsNone(first.rgbww_color)
        self.assertEqual(self.lamp.writes, [])
        await self.main.async_set_segments([[4,5,6]]*7)
        self.assertTrue(first.is_on)
        self.assertEqual(first.color_mode, 'color_temp')
        self.assertIsNotNone(first.color_temp_kelvin)
        self.assertIsNone(first.rgb_color)
        self.assertEqual(first.brightness, 255)
        self.assertEqual(self.lamp.writes[0]['elm']['steps'][0], list(const.FIXED_WHITE))
        self.assertEqual(self.main.extra_state_attributes['slot'], 256)

    async def test_dashboard_rgb_temperature_and_manual_mix(self):
        await self.ready()
        first, main = self.segment, self.main
        warm, cold = (self.numbers[k] for k in ('warm_white','cold_white'))
        output = lambda: self.lamp.writes[-1]['elm']['steps']
        await main.async_set_segments([[i,10,247] for i in range(7)], master_brightness=50,
                                      rest_brightness=74)
        rest = output()[1:]
        await first.async_turn_on(rgb_color=(120,13,90), brightness=153)
        self.assertEqual(first.rgb_color, (120,13,90))
        self.assertIsNone(first.rgbww_color)
        self.assertEqual(first.color_mode, 'rgb')
        self.assertEqual(first.brightness,153)
        self.assertEqual(self.numbers['first_brightness']._attr_native_value,60)
        self.assertEqual(self.mode._attr_current_option,'rgb')
        self.assertEqual((warm._attr_native_value,cold._attr_native_value),(0,0))
        self.assertEqual(output()[0][1:8],[120,13,90,0,0,0,30])
        await warm.async_set_native_value(66.0)
        await cold.async_set_native_value(17.0)
        self.assertEqual(first.color_mode,'rgbww')
        self.assertEqual(first.rgbww_color,(120,13,90,17,66))
        self.assertEqual(output()[0][1:8],[120,13,90,66,17,0,30])
        self.assertIsNone(first.color_temp_kelvin)
        self.assertIsNone(first.rgb_color)
        await first.async_turn_on(rgbww_color=[19,35,67,22,111])
        self.assertEqual(first.rgbww_color,(19,35,67,22,111))
        self.assertEqual((warm._attr_native_value,cold._attr_native_value),(111,22))
        self.assertEqual(output()[0],[0,19,35,67,111,22,0,30,0,0,0,0,1])
        for k,ww,cw in [(first._attr_min_color_temp_kelvin,255,0),
                        (first._attr_max_color_temp_kelvin,0,255)]:
            await first.async_turn_on(color_temp_kelvin=k)
            self.assertEqual(first.color_mode, 'color_temp')
            self.assertEqual(first.color_temp_kelvin,k)
            self.assertEqual(output()[0][1:8],[0,0,0,ww,cw,0,30])
            self.assertEqual((warm._attr_native_value,cold._attr_native_value),(ww,cw))
        await first.async_turn_on(color_temp_kelvin=3200)
        self.assertEqual(first.color_temp_kelvin,3200)
        self.assertEqual(sum(output()[0][4:6]),255)
        self.assertEqual(self.mode._attr_current_option,'white')
        await self.numbers['first_brightness'].async_set_native_value(40)
        self.assertEqual(first.brightness,102)
        self.assertEqual(first.color_temp_kelvin,3200)
        self.assertEqual(self.main.brightness,128)
        await self.flush_updates()
        self.assertEqual(self.reloads,[])
        self.assertEqual(self.entry.options['appearance']['requested_kelvin'],3200)
        self.assertTrue(all(v['elm']['steps'][1:]==rest for v in self.lamp.writes))
        self.assertTrue(all('state' not in v for v in self.lamp.writes[1:]))
        self.assertEqual(len(self.lamp.writes),9)

    async def test_white_order_from_options_preserves_calibration(self):
        await self.ready()
        await self.main.async_set_segments([[15,20,35]] * 7)
        opt = self.flow_mod.WizSegmentsConfigFlow.async_get_options_flow(self.entry)
        opt.config_entry, opt.hass = self.entry, self.hass
        data = dict(self.entry.options, white_order='cold_warm')
        result = await opt.async_step_init(data)
        self.hass.config_entries.async_update_entry(self.entry, options=result['data'])
        await self.flush_updates()
        self.assertEqual(self.reloads,[])
        self.assertEqual(len(self.lamp.writes),1)
        self.assertEqual(self.numbers['warm_white']._attr_native_value,10)
        self.assertEqual(self.numbers['cold_white']._attr_native_value,255)
        self.assertEqual(self.ctrl.appearance.whites,(255,10))
        await self.segment.async_turn_on(rgbww_color=(0,23,45,18,208))
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:6],[0,23,45,18,208])
        self.assertEqual(self.segment.rgbww_color,(0,23,45,18,208))
        await self.segment.async_turn_on(color_temp_kelvin=const.MIN_KELVIN)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:6],[0,0,0,0,255])
        await self.main.async_set_appearance(first_mode='white',white_1=255,white_2=10)
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0],list(const.FIXED_WHITE))
        bad = await opt.async_step_init(dict(data,white_order='wrong'))
        self.assertEqual(bad['errors'],{'base':'invalid_appearance'})

    async def test_off_white_with_saved_red_during_loop_and_restore(self):
        stored = dict(first_mode='white', first_rgb=[255, 0, 0], white_1=255, white_2=0,
                      first_brightness=0, rest_brightness=31, master_brightness=50,
                      white_order='warm_cold', last_first_brightness=35, requested_kelvin=2200)
        self.entry.options['appearance'] = dict(stored)
        await self.ready()
        await self.main.async_start_gradient(speed=10, spacing=15, interval=.25)
        worker = self.ctrl._task
        attrs = self.main.extra_state_attributes
        self.assertEqual((attrs['effective_first_pct'], attrs['effective_rest_pct']), (0, 16))
        self.assertEqual(self.main.brightness, 128)
        self.assertFalse(self.segment.is_on)
        self.assertIsNone(self.segment.color_mode)
        await self.next_frame()
        await self.segment.async_turn_on()
        await self.next_frame()
        self.assertTrue(self.segment.is_on)
        self.assertEqual(self.segment.color_temp_kelvin, 2200)
        self.assertEqual(self.ctrl.appearance.first_brightness, 35)
        await self.segment.async_turn_off()
        await self.next_frame()
        await self.flush_updates()
        self.assertFalse(self.segment.is_on)
        self.assertIs(self.ctrl._task, worker)
        self.assertEqual(self.main.effect, 'colorloop')
        self.assertEqual(self.entry.options['appearance'], stored)
        dark = [0] * 12 + [1]
        warm = [0, 0, 0, 0, 255, 0, 0, 18, 0, 0, 0, 0, 1]
        rows = [p['elm']['steps'] for p in self.lamp.writes]
        self.assertEqual([s[0] for s in rows], [dark, dark, warm, dark])
        self.assertEqual([p.get('state') for p in self.lamp.writes], [True, None, None, None])
        for steps in rows:
            self.assertEqual([v[7] for v in steps[1:]], [16] * 7)

    async def test_live_switch_gradient_segment_off_on_and_no_recorder_flood(self):
        await self.ready()
        first, main = self.segment, self.main
        go, done = asyncio.Queue(), asyncio.Queue()
        async def tick(_when):
            done.put_nowait(None)
            await go.get()
        self.ctrl._wait_next = tick
        await main.async_start_gradient(speed=10,spacing=15)
        await asyncio.wait_for(done.get(),2)
        worker = self.ctrl._task
        async def step():
            go.put_nowait(None)
            await asyncio.wait_for(done.get(),2)
            self.assertIs(worker,self.ctrl._task)
            row = self.lamp.writes[-1]
            self.assertNotIn('state',row)
            self.assertEqual(row['sceneId'],256)
            return row['elm']['steps'][0]
        await first.async_turn_on(brightness=153,rgb_color=[24,25,26])
        self.assertEqual(len(self.lamp.writes),1)
        self.assertEqual((await step())[1:8],[24,25,26,0,0,0,60])
        await first.async_turn_off()
        self.assertFalse(first.is_on)
        self.assertTrue(main.is_on)
        self.assertEqual(self.numbers['first_brightness']._attr_native_value,0)
        self.assertEqual(await step(), [0] * 12 + [1])
        await first.async_turn_on()
        self.assertEqual(first.brightness,153)
        self.assertEqual((await step())[7],60)
        await first.async_turn_on(color_temp_kelvin=const.MAX_KELVIN)
        self.assertEqual((await step())[1:8],[0,0,0,0,255,0,60])
        await first.async_turn_on(rgbww_color=(1,2,3,4,5))
        self.assertEqual((await step())[1:8],[1,2,3,5,4,0,60])
        await self.mode.async_select_option('gradient')
        await self.flush_updates()
        snapshot = (first.writes,main.writes,len(self.changes))
        for _ in range(30):
            frame = await step()
            self.assertEqual(first.rgb_color,tuple(frame[1:4]))
        self.assertEqual(len(self.lamp.writes),36)
        self.assertEqual(snapshot,(first.writes,main.writes,len(self.changes)))
        self.assertEqual(self.reloads,[])
        await first.async_turn_on(brightness=0)
        self.assertEqual(await step(), [0] * 12 + [1])
        self.assertTrue(self.lamp.state)
        self.assertEqual(main.effect,'colorloop')
        from wiz_unit.frames import rainbow
        for index, data in enumerate(self.lamp.writes):
            self.assertEqual([tuple(r[1:4]) for r in data['elm']['steps'][1:]],rainbow(-10*index,8,15))
            self.assertEqual([r[7] for r in data['elm']['steps'][1:]],[100]*7)
        await main.async_stop_gradient()
        self.assertTrue(worker.done())
        before = self.lamp.writes[-1]['elm']['steps'][1:]
        await first.async_turn_on(rgb_color=[157,0,45])
        self.assertFalse(self.ctrl.running)
        self.assertEqual(before,self.lamp.writes[-1]['elm']['steps'][1:])
        self.assertEqual(first.brightness,153)

    async def test_restore_mixed_color_level_and_mapping_across_restart(self):
        self.entry.options['appearance']={'first_mode':'white','first_brightness':43,
                                          'white_1':102,'white_2':5,'rest_brightness':74,
                                          'master_brightness':60,'first_rgb':[16,19,28]}
        await self.ready()
        self.assertEqual(self.ctrl.appearance.whites,(102,5))
        await self.ctrl.set_appearance(white_order='cold_warm')
        await self.segment.async_turn_on(rgbww_color=(9,19,29,39,49))
        await self.segment.async_turn_off()
        await self.flush_updates()
        self.assertEqual(self.entry.options['appearance']['last_first_brightness'],43)
        self.assertEqual(self.entry.options['appearance']['first_brightness'],0)
        await self.integration.async_unload_entry(self.hass,self.entry)
        for cancel in self.unload:
            cancel()
        self.unload.clear()
        self.entities.clear()
        writes = len(self.lamp.writes)
        await self.ready()
        self.assertEqual(len(self.lamp.writes),writes)
        self.assertIsNone(self.segment.is_on)
        self.assertIsNone(self.segment.color_mode)
        self.assertIsNone(self.segment.rgbww_color)
        with self.assertRaisesRegex(ValidationError, 'Hauptlicht'):
            await self.segment.async_turn_on()
        self.assertEqual(len(self.lamp.writes),writes)
        await self.main.async_set_segments([[0,1,5]]*7)
        self.assertFalse(self.segment.is_on)
        await self.segment.async_turn_on()
        self.assertTrue(self.segment.is_on)
        self.assertEqual(self.ctrl.appearance.first_brightness,43)
        self.assertEqual(self.segment.rgbww_color,(9,19,29,39,49))
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:8],[9,19,29,39,49,0,26])

    async def test_errors_are_non_mutating_and_availability_is_shared(self):
        await self.ready()
        bad_commands=[{'rgb_color':(1,2)}, {'rgbww_color':[1,2,3,4]}, {'brightness':True},
                      {'brightness':-1}, {'brightness':256}, {'color_temp_kelvin':-1},
                      {'color_temp_kelvin':4000,'rgb_color':[23,45,67]}]
        for args in bad_commands:
            with self.subTest(args=args),self.assertRaises(ValidationError):
                await self.segment.async_turn_on(**args)
        for invalid in (False, -1, 256, 20.5):
            with self.assertRaises(ValidationError):
                await self.numbers['warm_white'].async_set_native_value(invalid)
        self.assertEqual(self.changes,[])
        self.assertEqual(self.lamp.writes,[])
        self.lamp.reject.add('setPilot')
        with self.assertRaises(HAError):
            await self.segment.async_turn_on(rgb_color=(10,12,255))
        self.assertFalse(self.main.available)
        self.assertFalse(self.segment.available)
        self.assertEqual(self.changes,[])
        self.lamp.reject.clear()
        await self.main.async_update()
        self.assertTrue(self.segment.available)
        self.assertFalse(self.segment.is_on)


class HAWithVoluptuousStub(HAContract):
    modern = False
