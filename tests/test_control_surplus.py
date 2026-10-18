"""Regression cases for a derived surplus sensor lagging the meter trigger."""
import unittest
from types import SimpleNamespace as NS
from test_control import Model, control

class CurrentSurplusTests(unittest.TestCase):
    def evaluate(self, grid, command, stale, state='charging', fast=False):
        m = Model()
        for key, value in {
            'sensor.power_surplus': grid,
            'input_number.real_time_battery_power': command,
            'sensor.battery_surplus': stale,
            'sensor.battery_virtual_state': state,
            'input_number.battery_damping_percent': 50,
            'input_number.battery_power_limit': 3000,
            'input_number.battery_min_power_difference': 100,
            'sensor.indevolt_cms_sf2000_battery_soc': 50,
            'input_boolean.force_cheap_energy': 'off',
        }.items():
            m.s.put(key, value, 1000)
        ctx = {'trigger': NS(id='fast' if fast else 'smart_or_settings',
                           to_state=NS(attributes=NS(base_power_kw=1, weighted_load_change_kw=-0.4)))}
        for key, expr in control['actions'][0]['variables'].items():
            ctx[key] = m.render(expr, ctx)
        return ctx

    def test_export_jump_does_not_start_discharge_from_stale_deficit(self):
        x = self.evaluate(3.647, 0.151, -1.932)
        self.assertAlmostEqual(x['battery_surplus'], 3.798)
        self.assertAlmostEqual(x['new_power_kw'], 1.5755)  # 3 kW cap, 50% damping

    def test_import_jump_does_not_start_charge_from_stale_export(self):
        x = self.evaluate(-0.531, -0.116, 0.914, state='discharging')
        self.assertAlmostEqual(x['battery_surplus'], -0.647)
        self.assertAlmostEqual(x['new_power_kw'], -0.3815)

    def test_static_ignores_old_battery_command(self):
        x = self.evaluate(1, 2, -3, state='static')
        self.assertEqual(x['current'], 0)
        self.assertEqual(x['battery_surplus'], 1)
        self.assertEqual(x['new_power_kw'], 0.5)

    def test_fast_correction_uses_its_own_reference(self):
        x = self.evaluate(-3, 2, 4, fast=True)
        self.assertAlmostEqual(x['battery_surplus'], 0.8)
        self.assertAlmostEqual(x['new_power_kw'], 0.8)

    def test_derived_sensor_value_cannot_change_result(self):
        results = [self.evaluate(0.4, 0.6, stale)['new_power_kw']
                   for stale in [-3, 0, 3, 'unavailable']]
        self.assertEqual(results, [0.8] * 4)
