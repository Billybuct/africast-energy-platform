"""Statistics: paired differences, day-block bootstrap, skill scores, floors and coverage."""
import unittest

import numpy as np
import pandas as pd

import pandas as pd

from .support import config, lead_cell, metrics, origin_record, shipped_rule, test_rule, two_origin_records


class WindowTests(unittest.TestCase):
    def test_window_leads_expands_the_registered_window(self):
        self.assertEqual(metrics.window_leads([1, 6]), [1, 2, 3, 4, 5, 6])
        self.assertEqual(metrics.window_leads((3, 3)), [3])
        for bad in ([0, 6], [6, 1], [1, 49]):
            with self.assertRaises(ValueError):
                metrics.window_leads(bad)


class TableTests(unittest.TestCase):
    def table(self):
        return metrics.build_table(two_origin_records(), 'pv_power_kw')

    def test_table_keeps_signed_errors_and_labels_every_method(self):
        table = self.table()
        self.assertEqual(len(table), 2 * 2 * 48)
        for method in ('nwp_corrected', 'nwp_raw', 'smart_persistence', 'fengyun_blend'):
            self.assertIn(method, table.columns)
        self.assertTrue((table['fengyun_blend'] == 1.0).all())
        self.assertTrue((table['nwp_raw'] == 2.0).all())

    def test_missing_reference_values_are_skipped(self):
        records = two_origin_records(days=1)
        records[0]['leads'][1]['truth']['pv_power_kw'] = None
        table = metrics.build_table(records, 'pv_power_kw')
        self.assertEqual(len(table), 2 * 48 - 1)

    def test_per_lead_mae_is_the_mean_of_absolute_errors(self):
        table = metrics.build_table(two_origin_records(), 'pv_power_kw')
        frame = metrics.per_lead_mae(table, ['fengyun_blend', 'nwp_corrected'], range(1, 7))
        self.assertEqual(frame['lead'].tolist(), [1, 2, 3, 4, 5, 6])
        self.assertAlmostEqual(frame['fengyun_blend'].iloc[0], 1.0)
        self.assertAlmostEqual(frame['nwp_corrected'].iloc[0], 2.0)
        self.assertEqual(frame['pairs'].iloc[0], 4)

    def test_reference_floor_removes_trivial_night_pairs(self):
        table = self.table()
        table.loc[table['lead'] <= 24, 'truth'] = 0.0
        kept, excluded = metrics.apply_reference_floor(table, 0.5)
        self.assertEqual(excluded, 2 * 2 * 24)
        self.assertTrue((kept['truth'] >= 0.5).all())

    def test_coverage_drops_origins_with_too_few_leads(self):
        records = two_origin_records(days=1)
        for lead in range(40, 49):
            records[1]['leads'][lead]['truth']['pv_power_kw'] = None
        table = metrics.build_table(records, 'pv_power_kw')
        rule = test_rule()
        rule['windows'] = dict(rule['windows'], minimum_lead_coverage_short=6, minimum_lead_coverage_long=40)
        kept, dropped = metrics.apply_coverage(table, rule)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(kept['origin_utc'].unique()), 1)


class BootstrapTests(unittest.TestCase):
    def run_block(self, records, include_fallbacks=False, seed=20261104):
        table = metrics.build_table(records, 'pv_power_kw')
        return metrics.block_bootstrap_difference(table, 'fengyun_blend', 'nwp_corrected', [1, 2, 3, 4, 5, 6],
                                                  resamples=400, seed=seed, confidence_level=0.95,
                                                  include_fallbacks=include_fallbacks)

    def test_a_constant_difference_has_a_degenerate_interval(self):
        block = self.run_block(two_origin_records())
        self.assertAlmostEqual(block['difference'], -1.0)
        self.assertAlmostEqual(block['interval'][0], -1.0)
        self.assertAlmostEqual(block['interval'][1], -1.0)
        self.assertAlmostEqual(block['skill_score'], 0.5)
        self.assertEqual(block['days'], 2)
        self.assertEqual(block['pairs'], 2 * 2 * 6)

    def test_the_interval_is_reproducible_for_a_seed(self):
        records = self.varied()
        self.assertEqual(self.run_block(records)['interval'], self.run_block(records)['interval'])
        self.assertNotEqual(self.run_block(records)['interval'],
                            self.run_block(records, seed=12345)['interval'])

    def varying(self):
        records = two_origin_records(days=12)
        offset = 0
        for record in records:
            for lead, cell in record['leads'].items():
                wiggle = 0.02 * ((offset + lead) % 7 - 3)
                cell['methods']['fengyun_blend']['pv_power_kw'] = 100.0 + 1.0 + wiggle
                cell['methods']['nwp_corrected']['pv_power_kw'] = 100.0 + 2.0 + 2 * wiggle
            offset += 1
        return records

    def varied(self):
        return self.varying()

    def test_the_interval_brackets_the_point_estimate(self):
        block = self.run_block(self.varied())
        self.assertLess(block['interval'][0], block['difference'])
        self.assertGreater(block['interval'][1], block['difference'])
        self.assertLess(block['interval'][1], 0)
        self.assertEqual(block['days'], 12)

    def test_fallbacks_are_left_out_by_default(self):
        records = two_origin_records(days=2)
        records[0]['candidate_used'] = False
        records[0]['fallback_reason'] = 'insufficient_eligible_samples'
        for lead, cell in records[0]['leads'].items():
            cell['methods']['fengyun_blend']['pv_power_kw'] = cell['methods']['nwp_corrected']['pv_power_kw']
        excluded = self.run_block(records, include_fallbacks=False)
        included = self.run_block(records, include_fallbacks=True)
        self.assertEqual(excluded['pairs'], 3 * 6)
        self.assertEqual(included['pairs'], 4 * 6)
        self.assertAlmostEqual(excluded['difference'], -1.0)
        self.assertAlmostEqual(included['difference'], -0.75)

    def test_no_pairs_gives_nan_instead_of_a_number(self):
        table = metrics.build_table(two_origin_records(), 'pv_power_kw')
        table['candidate_used'] = False
        block = metrics.block_bootstrap_difference(table, 'fengyun_blend', 'nwp_corrected', [1, 2],
                                                   resamples=200, seed=1, confidence_level=0.95,
                                                   include_fallbacks=False)
        self.assertEqual(block['pairs'], 0)
        self.assertTrue(np.isnan(block['difference']))

    def test_daily_differences_are_per_day(self):
        frame = metrics.daily_differences(metrics.build_table(self.varied(), 'pv_power_kw'),
                                          'fengyun_blend', 'nwp_corrected', [1, 2, 3, 4, 5, 6])
        self.assertEqual(len(frame), 12)
        self.assertTrue((frame['difference'] < 0).all())

    def test_independent_days_uses_days_not_hours(self):
        table = metrics.build_table(two_origin_records(days=3), 'pv_power_kw')
        self.assertEqual(metrics.independent_days(table, [1, 2, 3, 4, 5, 6]), 3)
        table['candidate_used'] = False
        self.assertEqual(metrics.independent_days(table, [1, 2, 3, 4, 5, 6], candidate_used_only=True), 0)

    def test_window_mae_ignores_fallbacks_when_asked(self):
        table = metrics.build_table(two_origin_records(days=1), 'pv_power_kw')
        table['candidate_used'] = False
        self.assertAlmostEqual(metrics.window_mae(table, 'nwp_corrected', [1, 2]), 2.0)
        self.assertTrue(np.isnan(metrics.window_mae(table, 'nwp_corrected', [1, 2], include_fallbacks=False)))


def outlier_design(days=21):
    """One day where the candidate is 51 kW worse and twenty days where it is 1 kW better."""
    records = []
    for day in range(1, days + 1):
        candidate = 151.0 if day == 1 else 101.0          # absolute error 51 / 1
        leads = {lead: lead_cell(100.0, 500.0, {'nwp_corrected': (100.0, 500.0), 'nwp_raw': (100.0, 500.0),
                                               'smart_persistence': (100.0, 500.0),
                                               'fengyun_blend': (candidate, 500.0)})
                 for lead in range(1, 49)}
        records.append(origin_record(pd.Timestamp(f'2027-02-{day:02d}T06:00Z'), day=f'2027-02-{day:02d}', leads=leads))
    return records


def two_day_sign_design():
    """Day one: the candidate is 4 kW worse; day two: it is 4 kW better."""
    records = two_origin_records(days=2)
    for record in records:
        worse = record['day'] == '2027-01-01'
        for cell in record['leads'].values():
            cell['methods']['fengyun_blend']['pv_power_kw'] = 105.0 if worse else 101.0
            cell['methods']['nwp_corrected']['pv_power_kw'] = 101.0 if worse else 105.0
            cell['methods']['nwp_raw']['pv_power_kw'] = 101.0 if worse else 105.0
            cell['methods']['smart_persistence']['pv_power_kw'] = 101.0 if worse else 105.0
    return records


class IntervalShapeTests(unittest.TestCase):
    """The interval must be a percentile interval of the resampled days, not the extreme of them."""

    def block(self, records, seed=20261104, resamples=2000):
        table = metrics.build_table(records, 'pv_power_kw')
        return metrics.block_bootstrap_difference(table, 'fengyun_blend', 'nwp_corrected',
                                                  [1, 2, 3, 4, 5, 6], resamples=resamples, seed=seed,
                                                  confidence_level=0.95)

    def test_the_upper_bound_is_the_97_5_percentile_not_the_worst_resample(self):
        block = self.block(outlier_design())
        # 21 days: absolute candidate error 1 kW on twenty days and 51 kW on one. The mean is 71/21 kW;
        # the 97.5 % point of the resampled days is about 8 kW and the worst resample drawn about 13 kW,
        # so a bound clipped to the maximum would sit above 10.
        self.assertAlmostEqual(block['difference'], 71.0 / 21.0, places=6)
        self.assertGreater(block['interval'][1], 7.0)
        self.assertLess(block['interval'][1], 10.0)
        self.assertAlmostEqual(block['interval'][0], 1.0, places=6)

    def test_the_interval_does_not_depend_on_the_distance_between_weights(self):
        """Every day is drawn with the same weight; a single day must never be systematically left out."""
        block = self.block(two_day_sign_design(), resamples=400)
        self.assertAlmostEqual(block['difference'], 0.0, places=9)
        self.assertAlmostEqual(block['interval'][0], -4.0, places=6)
        self.assertAlmostEqual(block['interval'][1], 4.0, places=6)
        self.assertEqual(block['days'], 2)

    def test_the_interval_covers_both_signs_when_the_days_disagree(self):
        block = self.block(two_day_sign_design(), resamples=400, seed=99)
        self.assertLess(block['interval'][0], 0.0)
        self.assertGreater(block['interval'][1], 0.0)


class WindowMaeTests(unittest.TestCase):
    def test_the_window_error_is_the_mean_absolute_error(self):
        records = two_origin_records(days=1)
        first, second = records[0], records[1]
        for cell in first['leads'].values():
            cell['methods']['nwp_raw']['pv_power_kw'] = 102.0   # signed +2
        for cell in second['leads'].values():
            cell['methods']['nwp_raw']['pv_power_kw'] = 96.0    # signed -4
        table = metrics.build_table(records, 'pv_power_kw')
        self.assertAlmostEqual(metrics.window_mae(table, 'nwp_raw', [1]), 3.0)
        self.assertAlmostEqual(metrics.window_mae(table, 'nwp_raw', range(1, 49)), 3.0)

    def test_a_signed_mean_would_give_a_different_number(self):
        records = two_origin_records(days=1)
        for cell in records[0]['leads'].values():
            cell['methods']['nwp_raw']['pv_power_kw'] = 102.0
        for cell in records[1]['leads'].values():
            cell['methods']['nwp_raw']['pv_power_kw'] = 96.0
        table = metrics.build_table(records, 'pv_power_kw')
        signed = float(table.loc[table['lead'] == 1, 'nwp_raw'].mean())
        self.assertAlmostEqual(signed, -1.0)
        self.assertAlmostEqual(metrics.window_mae(table, 'nwp_raw', [1]), 3.0)


class EmptyTableTests(unittest.TestCase):
    def test_an_empty_input_still_produces_a_usable_table(self):
        table = metrics.build_table([], 'pv_power_kw')
        self.assertEqual(len(table), 0)
        self.assertIn('lead', table.columns)
        frame = metrics.per_lead_mae(table, ['fengyun_blend'], range(1, 3))
        self.assertTrue(np.isnan(frame['fengyun_blend']).all())


if __name__ == '__main__':
    unittest.main()
