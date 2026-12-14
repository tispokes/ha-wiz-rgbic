"""Check the adapter contract with HA test doubles, not a running HA Core instance."""
from __future__ import annotations

import asyncio
from importlib import import_module
import sys
from types import ModuleType, SimpleNamespace as Obj
from unittest.mock import patch

from support import HOST, MAC, ROOT, LocalTest, const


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

    def register(hass, domain, name, *, entity_domain, schema, func):
        assert domain == 'wiz_segments' and entity_domain == 'light'
        assert name not in hass.actions
        hass.actions[name] = (schema,func)

    mod('homeassistant.helpers.service', async_register_platform_entity_service=register)
    mod('homeassistant.components')
    mod('homeassistant.components.light', ColorMode=Obj(ONOFF='onoff', BRIGHTNESS='brightness'), LightEntity=Entity,
        LightEntityFeature=Obj(EFFECT=4))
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

        self.hass = Obj(actions={}, async_add_executor_job=asyncio.to_thread,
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
        self.assertEqual(len(self.entities), 8)
        light, speed, spacing, interval = self.entities[:4]
        self.assertEqual([n._attr_native_value for n in self.entities[1:7]], [12, 15, .5, 100, 100, 100])
        self.assertFalse(light.is_on)
        self.assertEqual(light.effect,'off')
        self.assertEqual(light._attr_device_info['identifiers'], {('wiz_segments',MAC)})
        self.assertEqual(len(self.lamp.writes), 0)
        self.assertEqual(set(self.hass.actions), {'start_gradient','stop_gradient','set_segments','set_appearance'})
        for _, method in self.hass.actions.values():
            self.assertTrue(callable(getattr(light,method)))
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
        self.assertEqual(form['first_mode']['options'], ['white','rgb','gradient'])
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
        self.assertEqual([n._attr_native_value for n in self.entities[4:7]], [40,90,50])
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
        light, _, _, _, first, rest, master, mode = self.entities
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
        self.assertEqual(self.lamp.writes[-1]['elm']['steps'][0][1:8],[4,5,6,0,0,0,0])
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


class HAWithVoluptuousStub(HAContract):
    modern = False
