"""Local regression tests using YAML templates and simulated Home Assistant states."""

from pathlib import Path
from types import SimpleNamespace
import unittest
import yaml
from jinja2.nativetypes import NativeEnvironment
ROOT = Path(__file__).resolve().parents[1]

class Loader(yaml.SafeLoader):
    pass
Loader.add_multi_constructor('!', lambda loader, tag, node: loader.construct_scalar(node))

def read(name):
    return yaml.load((ROOT / name).read_text(), Loader=Loader)
autos = read('automations.yaml')
config = read('configuration.yaml')
by_id = {x['id']: x for x in autos}
MEM = 'input_boolean.boiler_requested_on'
BLOCK = 'input_boolean.boiler_block_battery'
PLUG = 'switch.advanced_energy_monitoring_smartplug_for_boiler'

class Harness:

    def __init__(self, memory='off', plug='off', fail=False):
        self.states = {MEM: memory, BLOCK: 'off', PLUG: plug}
        self.events = []
        self.fail = fail

    def render(self, v, context):
        if not isinstance(v, str):
            return v
        return NativeEnvironment().from_string(v).render(is_state=lambda e, s: self.states.get(e) == s, **context)

    def run(self, actions, context=None):
        context = {} if context is None else context
        for step in actions:
            if 'variables' in step:
                for k, v in step['variables'].items():
                    context[k] = self.render(v, context)
            elif 'if' in step:
                if all((self.render(c['value_template'], context) for c in step['if'])):
                    self.run(step['then'], context)
            elif 'delay' in step:
                self.events.append(('delay', step['delay']['seconds']))
            else:
                action = self.render(step['action'], context)
                target = step.get('target', {}).get('entity_id')
                self.events.append((action, target))
                if action.startswith('input_boolean.'):
                    self.states[target] = 'on' if action.endswith('turn_on') else 'off'
                elif action.startswith('switch.') and self.fail and (not step.get('continue_on_error', False)):
                    raise RuntimeError('Simulated plug communication failure')

    def on(self):
        self.run(by_id['1743148795916']['actions'])

    def blocks(self):
        return sum((x == ('input_boolean.turn_on', BLOCK) for x in self.events))

class BoilerFixTests(unittest.TestCase):

    def test_first_on_then_repeated_on_with_frozen_statuses(self):
        for physical in ('on', 'off', 'unknown', 'unavailable'):
            with self.subTest(physical=physical):
                h = Harness(plug=physical)
                h.on()
                h.on()
                h.on()
                self.assertEqual(h.blocks(), 1)
                self.assertEqual(sum((a == 'switch.turn_on' for a, _ in h.events)), 3)
                self.assertEqual(h.states[MEM], 'on')
                self.assertEqual(h.states[BLOCK], 'off')
                self.assertEqual(h.events.count(('delay', 30)), 1)

    def test_restored_on_request_never_reblocks(self):
        for physical in ('on', 'off', 'unknown', 'unavailable'):
            with self.subTest(physical=physical):
                h = Harness(memory='on', plug=physical)
                h.on()
                self.assertEqual(h.blocks(), 0)
                self.assertEqual(sum((a == 'switch.turn_on' for a, _ in h.events)), 1)

    def test_failed_on_does_not_leave_battery_blocked(self):
        h = Harness(fail=True)
        h.on()
        h.on()
        self.assertEqual(h.states[BLOCK], 'off')
        self.assertEqual(h.blocks(), 1)
        self.assertEqual(sum((a == 'switch.turn_on' for a, _ in h.events)), 2)

    def test_off_resets_intent_despite_stale_on_status(self):
        for ident in ('1743148921956',):
            with self.subTest(automation=ident):
                h = Harness(memory='on', plug='on')
                h.run(by_id[ident]['actions'])
                self.assertEqual(h.states[MEM], 'off')
                h.on()
                self.assertEqual(h.blocks(), 1)

    def test_failed_off_still_records_off_request(self):
        h = Harness(memory='on', plug='on', fail=True)
        with self.assertRaises(RuntimeError):
            h.run(by_id['1743148921956']['actions'])
        self.assertEqual(h.states[MEM], 'off')

    def test_manual_switch_transitions_sync_memory(self):
        sync = by_id['1789000000005']
        for state in ('on', 'off'):
            h = Harness(memory='off' if state == 'on' else 'on')
            h.run(sync['actions'], {'trigger': SimpleNamespace(id=state)})
            self.assertEqual(h.states[MEM], state)
        self.assertEqual({(x['from'], x['to']) for x in sync['triggers']}, {('on', 'off'), ('off', 'on')})

    def test_power_and_stale_physical_state_do_not_gate_on_request(self):
        text = str(by_id['1743148795916']['actions'])
        self.assertNotIn('smartplug_for_boiler_power', text)
        self.assertNotIn("is_state('" + PLUG, text)

    def test_helper_restores_instead_of_resetting_initial(self):
        self.assertNotIn('initial', config['input_boolean']['boiler_requested_on'])

    def test_public_automation_ids_are_unique(self):
        self.assertEqual(len(by_id), len(autos))
        self.assertEqual({x['alias'] for x in autos}, {'Boiler on', 'Boiler off', 'battery control', 'battery reset memory on static', 'Boiler Safety Block Turn Off', 'Boiler virtual state follows switch changes'})
if __name__ == '__main__':
    unittest.main(verbosity=2)
