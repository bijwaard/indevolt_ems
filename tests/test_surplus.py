"""Check DSMR settling gates against staggered import/export updates."""
import unittest
from types import SimpleNamespace as NS
from test_control import Model, c

class SurplusTests(unittest.TestCase):
    def setUp(self):
        self.m = Model()
        self.block = c['template'][0]
        self.sensor = self.block['sensor'][0]
        self.prod = 'sensor.electricity_meter_power_production'
        self.cons = 'sensor.electricity_meter_power_consumption'
        self.m.s.put(self.prod, 0.684, 999)
        self.m.s.put(self.cons, 0, 999)

    def gate(self, t, id='0'):
        self.m.t = t
        return self.m.render(self.block['conditions'][0]['value_template'], {'trigger': NS(id=id)})

    def test_staggered_pair_only_publishes_final_difference(self):
        self.m.s.put(self.prod, 0.684, 1000)
        self.m.s.put(self.cons, 1.887, 1000.045)
        self.assertFalse(self.gate(1000.250))
        self.assertTrue(self.gate(1000.296))
        self.assertAlmostEqual(self.m.render(self.sensor['state'], {}), -1.203)

    def test_unchanged_zero_does_not_block_update(self):
        self.m.s.put(self.prod, 0.5, 1000)
        self.assertTrue(self.gate(1000.251))
        self.assertEqual(self.m.render(self.sensor['state'], {}), 0.5)

    def test_reverse_update_order(self):
        self.m.s.put(self.cons, 1, 1000)
        self.m.s.put(self.prod, 0, 1000.045)
        self.assertFalse(self.gate(1000.250))
        self.assertTrue(self.gate(1000.296))

    def test_unknown_source_publishes_unavailable(self):
        self.m.s.put(self.cons, 'unavailable', 1000)
        self.assertTrue(self.gate(1000.251))
        self.assertFalse(self.m.render(self.sensor['availability'], {}))

    def test_startup_initializes_sensor(self):
        self.assertTrue(self.gate(999, 'initialize'))
        self.assertTrue(self.m.render(self.sensor['availability'], {}))
