"""Local regression tests using YAML templates and simulated Home Assistant states."""

import datetime as dt, math, unittest, ast
from types import SimpleNamespace as NS
from pathlib import Path
import yaml
from jinja2.nativetypes import NativeEnvironment
P = Path(__file__).resolve().parents[1]

class Loader(yaml.SafeLoader):
    pass
Loader.add_multi_constructor('!', lambda l, t, n: l.construct_scalar(n))
c = yaml.load((P / 'configuration.yaml').read_text(), Loader=Loader)
a = yaml.load((P / 'automations.yaml').read_text(), Loader=Loader)
fast = c['template battery_fast'][1]
control = next((x for x in a if x['alias'] == 'battery control'))

def date(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc)

class States:

    def __init__(self):
        self.data = {}

    def put(self, key, value, t, attrs=None):
        self.data[key] = NS(state=str(value), last_changed=date(t), last_updated=date(t), attributes=attrs or {})

    def __call__(self, key):
        return self.data[key].state if key in self.data else 'unknown'

    def __getattr__(self, domain):
        return NS(**{k.split('.')[1]: v for k, v in self.data.items() if k.startswith(domain + '.')})

class Model:

    def __init__(self):
        self.t = 1000
        self.s = States()
        self.env = NativeEnvironment()
        for k, v in [('input_number.battery_fast_weight', 100), ('input_number.battery_response_settle_seconds', 10), ('input_number.real_time_battery_power', 2), ('sensor.power_surplus', 0)]:
            self.s.put(k, v, 980)
        self.s.put('sensor.battery_fast_surplus', 0, 980)

    def render(self, text, ctx):

        def ts(x, default=0):
            return x.timestamp() if hasattr(x, 'timestamp') else default
        result = self.env.from_string(text).render(states=self.s, state_attr=lambda k, a: self.s.data[k].attributes.get(a), as_timestamp=ts, now=lambda: date(self.t), is_number=lambda x: str(x) not in ('None', 'unknown', 'unavailable') and math.isfinite(float(x)), is_state=lambda k, v: self.s(k) == v, **ctx) if isinstance(text, str) else text
        if isinstance(result, str):
            try:
                return ast.literal_eval(result.strip())
            except (ValueError, SyntaxError):
                return result.strip()
        return result

    def update(self, t, ct, source='ct', event=None):
        self.t = t
        if source == 'ct':
            self.s.put('sensor.battery_ct_surplus', ct, t, {'received_at': t, 'battery_command_kw': float(self.s('input_number.real_time_battery_power'))})
        ctx = {'trigger': NS(id=source, event=NS(data=event or {}))}
        for k, v in fast['variables'].items():
            ctx[k] = self.render(v, ctx)
        sn = fast['sensor'][0]
        attrs = {k: self.render(v, ctx) for k, v in sn['attributes'].items()}
        self.s.put('sensor.battery_fast_surplus', self.render(sn['state'], ctx), t, attrs)
        return attrs

    def command(self, value, t):
        self.s.put('input_number.real_time_battery_power', value, t)

class Tests(unittest.TestCase):

    def test_delayed_charge_reduction_is_not_reapplied(self):
        m = Model()
        m.update(1000, 0)
        x = m.update(1001, -2)
        self.assertEqual(x['weighted_load_change_kw'], -2)
        m.command(1, 1001)
        for t, ct in [(1002, -2), (1005, -2), (1008, -1)]:
            x = m.update(t, ct)
            self.assertFalse(x['ready'])
            self.assertEqual(x['weighted_load_change_kw'], 0)
        x = m.update(1011, -1)
        self.assertTrue(x['ready'])
        self.assertEqual(x['base_power_kw'], 1)
        self.assertEqual(x['weighted_load_change_kw'], 0)
        self.assertEqual(m.update(1012, -1)['weighted_load_change_kw'], 0)
        self.assertAlmostEqual(m.update(1013, -1.4)['weighted_load_change_kw'], -0.4)

    def test_delayed_charge_increase_does_not_self_amplify(self):
        m = Model()
        m.update(1000, 0)
        x = m.update(1001, 2)
        self.assertEqual(x['weighted_load_change_kw'], 2)
        m.command(3, 1001)
        for t in range(1002, 1011):
            self.assertFalse(m.update(t, 2 if t < 1007 else 1)['ready'])
        x = m.update(1011, 1)
        self.assertTrue(x['ready'])
        self.assertEqual(x['weighted_load_change_kw'], 0)

    def test_new_command_restarts_wait(self):
        m = Model()
        m.update(1000, 0)
        m.command(1, 1001)
        m.update(1005, -1)
        m.command(0.5, 1008)
        self.assertFalse(m.update(1011, -0.5)['ready'])
        self.assertTrue(m.update(1018, -0.5)['ready'])

    def test_anchor_during_response_does_not_activate_fast_control(self):
        m = Model()
        m.update(1000, 0)
        m.command(1, 1001)
        self.assertFalse(m.update(1002, None, 'anchor', {'base_power_kw': 1, 'smart_surplus_kw': -0.5})['ready'])
        self.assertEqual(m.update(1011, -1)['weighted_load_change_kw'], 0)

    def test_offset_cancels(self):
        m = Model()
        m.update(1000, 0.2)
        self.assertAlmostEqual(m.update(1001, 0.7)['weighted_load_change_kw'], 0.5)

    def test_disabled_ct(self):
        m = Model()
        m.s.put('input_number.battery_fast_weight', 0, 999)
        self.assertFalse(m.update(1000, 0)['ready'])

    def test_stale_ct_and_stale_smart_meter(self):
        m = Model()
        m.update(1000, 0)
        self.assertFalse(m.update(1016, None, 'watchdog')['ready'])
        m = Model()
        self.assertFalse(m.update(1101, 0)['ready'])

    def test_settling_setting(self):
        m = Model()
        m.s.put('input_number.battery_response_settle_seconds', 20, 999)
        m.update(1000, 0)
        m.command(1, 1001)
        self.assertFalse(m.update(1011, -1)['ready'])
        self.assertTrue(m.update(1021, -1)['ready'])

    def test_block_allows_reduction_for_fast_and_slow(self):
        m = Model()
        guard = control['actions'][1]['choose'][0]['conditions'][1]['value_template']
        m.s.put('input_boolean.boiler_block_battery', 'on', 1000)
        for fast_update in (True, False):
            self.assertTrue(m.render(guard, dict(fast_update=fast_update, new_power_kw=1.5, current=2)))
            self.assertFalse(m.render(guard, dict(fast_update=fast_update, new_power_kw=2.5, current=2)))
            self.assertFalse(m.render(guard, dict(fast_update=fast_update, new_power_kw=0.5, current=-1)))

    def test_late_fast_trigger_after_command_is_rejected(self):
        m = Model()
        attrs = m.update(1000, 0)
        m.s.put('input_boolean.force_cheap_energy', 'off', 980)
        m.command(1, 1000.1)
        m.t = 1000.2
        cond = control['conditions'][0]['value_template']
        self.assertFalse(m.render(cond, {'trigger': NS(id='fast', to_state=NS(attributes=attrs))}))

    def test_public_helpers_and_names_are_consistent(self):
        helpers = yaml.load((P / 'examples/helpers.yaml').read_text(), Loader=Loader)
        self.assertEqual(c['input_number'], helpers['input_number'])
        self.assertEqual(c['input_boolean'], helpers['input_boolean'])
        self.assertNotIn('energy_surplus', (P / 'configuration.yaml').read_text() + (P / 'automations.yaml').read_text())
        self.assertEqual(len({x['id'] for x in a}), len(a))
if __name__ == '__main__':
    unittest.main(verbosity=2)
