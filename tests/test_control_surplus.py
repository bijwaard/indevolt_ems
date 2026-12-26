"""Regression cases for a derived surplus sensor lagging the meter trigger."""
import unittest
from types import SimpleNamespace as NS
from test_control import Model, control

class CurrentSurplusTests(unittest.TestCase):
    def evaluate(self, grid, command, stale, state='charging', fast=False, pv=10, force='off', schedule='off'):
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
            'sensor.total_pv_generation': pv,
            'input_boolean.force_cheap_energy': force,
            'input_boolean.price_schedule_battery': schedule,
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


    def test_pv_surplus_charging_is_capped_by_available_generation(self):
        x = self.evaluate(3, 0, 3, pv=0.6)
        self.assertAlmostEqual(x['target'], 0.6)
        self.assertAlmostEqual(x['new_power_kw'], 0.3)

    def test_existing_charge_is_immediately_capped_if_pv_falls(self):
        x = self.evaluate(0.5, 2, 99, pv=0.6)
        self.assertAlmostEqual(x['target'], 0.6)
        self.assertAlmostEqual(x['new_power_kw'], 0.6)

    def test_unknown_or_unavailable_pv_skips_the_extra_cap(self):
        for pv in ('unknown', 'unavailable'):
            with self.subTest(pv=pv):
                x = self.evaluate(3, 0, 3, pv=pv)
                self.assertFalse(x['pv_generation_available'])
                self.assertEqual(x['target'], 3)
                self.assertEqual(x['new_power_kw'], 1.5)

    def test_valid_zero_pv_still_caps_surplus_charging_at_zero(self):
        x = self.evaluate(3, 0, 3, pv=0)
        self.assertTrue(x['pv_generation_available'])
        self.assertEqual(x['target'], 0)
        self.assertEqual(x['new_power_kw'], 0)

    def test_force_and_scheduled_cheap_charging_bypass_pv_cap(self):
        for force, schedule in [('on', 'off'), ('off', 'on')]:
            with self.subTest(force=force, schedule=schedule):
                x = self.evaluate(0.5, 0, 0.5, pv=0.2, force=force, schedule=schedule)
                self.assertEqual(x['target'], 3)
                self.assertEqual(x['new_power_kw'], 3)
                self.assertGreater(x['new_power_kw'], 0.2)

    def test_pv_cap_correction_bypasses_minimum_difference(self):
        guard = control['actions'][1]['choose'][0]['conditions'][2]['value_template']
        m = Model()
        args = {'is_force_cheap': False, 'pv_generation_available': True,
                'current': 0.65, 'pv_generation_kw': 0.6,
                'target': 0.6, 'min_difference_kw': 0.1}
        self.assertTrue(m.render(guard, args))
        args['current'] = 0.5
        self.assertFalse(m.render(guard, args))
        args.update(pv_generation_available=False, current=0.65, pv_generation_kw=0)
        self.assertFalse(m.render(guard, args))

    def test_pv_cap_does_not_limit_discharge(self):
        x = self.evaluate(-2, 0, -2, pv=0)
        self.assertEqual(x['target'], -2)
        self.assertEqual(x['new_power_kw'], -1)

    def test_battery_control_reacts_to_pv_generation_changes(self):
        trigger_entities = control['triggers'][0]['entity_id']
        self.assertIn('sensor.total_pv_generation', trigger_entities)

    def test_derived_sensor_value_cannot_change_result(self):
        results = [self.evaluate(0.4, 0.6, stale)['new_power_kw']
                   for stale in [-3, 0, 3, 'unavailable']]
        self.assertEqual(results, [0.8] * 4)
