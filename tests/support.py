"""Helpers for offline tests that require neither Home Assistant nor a network."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import types
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / 'custom_components' / 'wiz_segments'
# Allow relative imports in the standalone controller without importing HA.
package = types.ModuleType('wiz_unit')
package.__path__ = [str(INTEGRATION)]
sys.modules['wiz_unit'] = package

from wiz_unit import const, profiles
from wiz_unit.connection import Connection
from wiz_unit.controller import Controller

MAC = '02aa11223344'
HOST = '192.168.50.22'


class Transport:
    """Replace only the datagram transport so the real WiZ library still runs."""

    def __init__(self, lamp, protocol, addr):
        self.lamp = lamp
        self.protocol = protocol
        self.addr = addr
        self.closed = False

    def get_extra_info(self, name):
        assert name == 'peername'
        return self.addr

    def is_closing(self):
        return self.closed

    def close(self):
        self.closed = True

    def sendto(self, data, addr):
        assert not self.closed and addr == self.addr and addr[1] == 38899
        assert isinstance(data, bytes)
        request = json.loads(data)
        self.lamp.messages.append(request)
        result = self.lamp.handle(request)
        if result is not None:
            asyncio.get_running_loop().call_soon(
                self.protocol.datagram_received, json.dumps(result).encode(), self.addr
            )


class Lamp:
    def __init__(self):
        self.messages = []
        self.transports = []
        self.mac = MAC
        self.state = False
        self.scene = 0
        self.report_mac = True
        self.report_scene = True
        self.drop = set()
        self.reject = set()
        self.invalid_state = False
        self.wrote = asyncio.Event()

    async def create(self, protocol_factory, *, remote_addr):
        protocol = protocol_factory()
        transport = Transport(self, protocol, remote_addr)
        self.transports.append(transport)
        protocol.connection_made(transport)
        return transport, protocol

    @property
    def writes(self):
        return [message['params'] for message in self.messages if message['method'] == 'setPilot']

    def handle(self, request):
        name = request['method']
        if name in self.reject:
            return {'method': name, 'result': {'success': False}}
        if name == 'getSystemConfig':
            reply = {'mac': self.mac.upper(), 'moduleName': 'ESP25_MHORGB_01', 'fwVersion': '1.39.4'}
        elif name == 'getPilot':
            reply = {'state': 'unknown' if self.invalid_state else self.state}
            if self.report_mac:
                reply['mac'] = self.mac
            if self.report_scene:
                reply['sceneId'] = self.scene
        elif name == 'setPilot':
            params = request['params']
            assert params.get('mac') == self.mac
            if 'elm' in params:
                assert params['sceneId'] == 256
                self.scene = params['sceneId']
            else:
                assert params == {'mac': self.mac, 'state': False}
            self.state = params.get('state', self.state)
            self.wrote.set()
            reply = {'success': True}
        else:
            raise AssertionError(f'Unerwartete Methode {name}')
        if name in self.drop:
            return None
        return {'method': name, 'result': reply}


class LocalTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.lamp = Lamp()
        self.enterContext(patch.object(asyncio.get_running_loop(), 'create_datagram_endpoint', self.lamp.create))
        self.lib = profiles.load_profile(const.DEFAULT_SHA)

    async def make_controller(self):
        self.link = Connection(self.lib, HOST, 8, MAC)
        state = await self.link.initialize()
        ctrl = Controller(self.link, state, asyncio.create_task)
        self.addAsyncCleanup(ctrl.close)
        return ctrl

    async def next_frame(self, timeout=1.5):
        self.lamp.wrote.clear()
        await asyncio.wait_for(self.lamp.wrote.wait(), timeout)
        await asyncio.sleep(0)


async def wait_for(condition, timeout=1.5):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.005)
