"""Unit tests for optional boiler PV threshold and shared MQTT includes."""

from datetime import datetime, timezone
import math
from pathlib import Path
import unittest
from types import SimpleNamespace as NS
import yaml
from jinja2.nativetypes import NativeEnvironment

ROOT = Path(__file__).resolve().parents[1]

class Loader(yaml.SafeLoader):
    pass
Loader.add_multi_constructor('!', lambda loader, tag, node: loader.construct_scalar(node))

def read(name):
    return yaml.load((ROOT / name).read_text(), Loader=Loader)

def is_number(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False

class PVThresholdTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = read('configuration.yaml')
        cls.automations = read('automations.yaml')
        cls.boiler_on = next(a for a in cls.automations if a['alias'] == 'Boiler on')
        cls.boiler_off = next(a for a in cls.automations if a['alias'] == 'Boiler off')
        cls.trigger_gate = cls.boiler_on['triggers'][0]['value_template']
        cls.condition_gate = next(c['value_template'] for c in cls.boiler_on['conditions'][1]['conditions'] if c['condition'] == 'template')
        cls.pv_sensor = next(s for section in cls.config['template'] if isinstance(section, dict) for s in section.get('sensor', []) if s.get('unique_id') == 'total_pv_generation')

    def setUp(self):
        self.states = {
            'sensor.battery_surplus': '2.0',
            'input_number.boiler_surplus_on_threshold': '1.8',
            'input_boolean.boiler_pv_threshold_enabled': 'on',
            'input_number.boiler_pv_on_threshold': '1.8',
            'sensor.total_pv_generation': '2.0',
            'input_boolean.boiler_block_battery': 'off',
            'input_boolean.force_cheap_energy': 'off',
            'input_boolean.price_schedule_boiler': 'off',
        }
        self.now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)

    def state(self, entity):
        return self.states.get(entity, 'unknown')

    def render(self, template, context=None):
        result = NativeEnvironment().from_string(template).render(
            states=self.state,
            is_state=lambda entity, value: self.state(entity) == value,
            is_number=is_number,
            now=lambda: self.now,
            as_timestamp=self.timestamp,
            **(context or {}),
        )
        return result is True or str(result).strip().lower() == 'true'

    @staticmethod
    def timestamp(value, default=0):
        if isinstance(value, datetime):
            return value.timestamp()
        try:
            return datetime.fromisoformat(str(value)).timestamp()
        except (TypeError, ValueError):
            return default

    def can_start(self):
        if self.states['input_boolean.boiler_block_battery'] != 'off':
            return False
        for condition in self.boiler_on['conditions'][1]['conditions']:
            if condition['condition'] == 'template' and self.render(condition['value_template']):
                return True
            if condition['condition'] == 'state' and self.state(condition['entity_id']) == condition['state']:
                return True
        return False

    def test_gate_off_ignores_missing_pv_value(self):
        self.states['input_boolean.boiler_pv_threshold_enabled'] = 'off'
        self.states['sensor.total_pv_generation'] = 'unavailable'
        self.assertTrue(self.render(self.trigger_gate))
        self.assertTrue(self.can_start())

    def test_gate_on_requires_pv_at_or_above_threshold(self):
        for pv, expected in [('1.8', True), ('2.1', True), ('1.79', False), ('0', False)]:
            with self.subTest(pv=pv):
                self.states['sensor.total_pv_generation'] = pv
                self.assertEqual(self.render(self.trigger_gate), expected)
                self.assertEqual(self.can_start(), expected)

    def test_valid_zero_is_numeric_and_passes_zero_threshold(self):
        self.states['sensor.total_pv_generation'] = '0'
        self.states['input_number.boiler_pv_on_threshold'] = '0'
        self.assertTrue(self.render(self.trigger_gate))
        self.assertTrue(self.can_start())

    def test_missing_or_unavailable_pv_skips_only_the_extra_gate(self):
        for pv in ('unknown', 'unavailable', 'not-a-number'):
            with self.subTest(pv=pv):
                self.states['sensor.total_pv_generation'] = pv
                self.assertTrue(self.render(self.trigger_gate))
                self.assertTrue(self.can_start())
                self.states['sensor.battery_surplus'] = '1.8'
                self.assertFalse(self.render(self.trigger_gate))
                self.states['sensor.battery_surplus'] = '2.0'

    def test_pv_gate_does_not_block_force_or_price_schedule_overrides(self):
        self.states['sensor.total_pv_generation'] = 'unavailable'
        for entity in ('input_boolean.force_cheap_energy', 'input_boolean.price_schedule_boiler'):
            with self.subTest(entity=entity):
                self.states[entity] = 'on'
                self.assertTrue(self.can_start())
                self.states[entity] = 'off'

    def test_price_window_end_triggers_boiler_off_when_surplus_is_low_enough(self):
        trigger = next((t for t in self.boiler_off['triggers']
                        if t.get('entity_id') == 'input_boolean.price_schedule_boiler'
                        and t.get('to') == 'off'), None)
        self.assertIsNotNone(trigger)
        self.assertEqual(trigger.get('id'), 'price_window_ended')
        self.states['input_boolean.force_cheap_energy'] = 'off'
        self.states['input_boolean.price_schedule_boiler'] = 'off'
        self.states['sensor.battery_surplus'] = '1.8'
        guard = self.boiler_off['actions'][0]['value_template']
        self.assertTrue(self.render(guard, {'trigger': NS(id='price_window_ended')}))
        self.states['input_boolean.force_cheap_energy'] = 'on'
        self.assertFalse(self.render(guard, {'trigger': NS(id='price_window_ended')}))

    def test_surplus_threshold_remains_strict(self):
        self.states['sensor.battery_surplus'] = '1.8'
        self.assertFalse(self.render(self.trigger_gate))
        self.states['sensor.battery_surplus'] = '1.81'
        self.assertTrue(self.render(self.trigger_gate))

    def test_total_pv_sensor_requires_fresh_numeric_reports_and_counts_zero(self):
        self.states.update({
            'sensor.solar_panel_triphase': '0',
            'sensor.solar_panel_delivery2': '0',
            'sensor.solar_panel_triphase_last_report': self.now.isoformat(),
            'sensor.solar_panel_delivery2_last_report': self.now.isoformat(),
        })
        self.assertTrue(self.render(self.pv_sensor['availability']))
        state = NativeEnvironment().from_string(self.pv_sensor['state']).render(states=self.state)
        self.assertEqual(float(state), 0.0)
        self.states['sensor.solar_panel_delivery2_last_report'] = datetime.fromtimestamp(self.now.timestamp() - 121, timezone.utc).isoformat()
        self.assertFalse(self.render(self.pv_sensor['availability']))
        self.states['sensor.solar_panel_triphase'] = 'unknown'
        self.assertFalse(self.render(self.pv_sensor['availability']))

    def test_pv_fragments_are_single_mappings_included_by_both_variants(self):
        includes = set()
        for name in ('mqtt_without_smartmeter.yaml', 'mqtt_with_smartmeter.yaml'):
            sensors = read(name)['sensor']
            refs = [sensor for sensor in sensors if isinstance(sensor, str) and sensor.startswith('mqtt_pv/')]
            self.assertEqual(len(refs), 6)
            self.assertEqual(len(set(refs)), 6)
            if not includes:
                includes = set(refs)
            else:
                self.assertEqual(set(refs), includes)
        for ref in includes:
            fragment = read(ref)
            self.assertIsInstance(fragment, dict)
            self.assertIn('name', fragment)

    def test_pv_enable_helper_is_declared_once(self):
        source = (ROOT / 'configuration.yaml').read_text()
        self.assertEqual(source.count('  boiler_pv_threshold_enabled:'), 1)

if __name__ == '__main__':
    unittest.main(verbosity=2)
