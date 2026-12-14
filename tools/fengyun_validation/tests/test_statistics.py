"""What ``pipeline.statistics`` puts in the result: fallbacks out of the primary test, absolute errors."""
import unittest

from .support import pipeline, test_rule, two_origin_records

RULE = None


def rule():
    global RULE
    if RULE is None:
        RULE = test_rule()
    return RULE


def design_with_one_fallback():
    """Four origins on two days; one origin fell back and carries a difference of exactly zero."""
    records = two_origin_records(days=2)
    for record in records:
        for cell in record['leads'].values():
            cell['methods']['fengyun_blend']['pv_power_kw'] = 101.0   # absolute error 1
            cell['methods']['nwp_corrected']['pv_power_kw'] = 103.0   # absolute error 3
    fallen_back = records[1]
    fallen_back['candidate_used'] = False
    fallen_back['fallback_reason'] = 'insufficient_eligible_samples'
    for cell in fallen_back['leads'].values():
        cell['methods']['fengyun_blend']['pv_power_kw'] = cell['methods']['nwp_corrected']['pv_power_kw']
    return records


class StatisticsTests(unittest.TestCase):
    def test_the_primary_block_uses_only_origins_where_the_candidate_was_used(self):
        statistics = pipeline.statistics(design_with_one_fallback(), rule())
        block = statistics['paired']['pv_power_kw']['nwp_corrected']
        self.assertEqual(block['short_primary']['pairs'], 18)
        self.assertEqual(block['short_including_fallbacks']['pairs'], 24)
        self.assertAlmostEqual(block['short_primary']['difference'], -2.0)
        self.assertAlmostEqual(block['short_including_fallbacks']['difference'], -1.5)
        self.assertFalse(block['short_primary']['include_fallbacks'])
        self.assertTrue(block['short_including_fallbacks']['include_fallbacks'])
        self.assertEqual(block['long_primary']['pairs'], 18 * 8)
        self.assertEqual(block['long_including_fallbacks']['pairs'], 24 * 8)

    def test_all_three_baselines_get_both_blocks(self):
        statistics = pipeline.statistics(design_with_one_fallback(), rule())
        for baseline in ('nwp_corrected', 'nwp_raw', 'smart_persistence'):
            self.assertEqual(set(statistics['paired']['pv_power_kw'][baseline]),
                             {'short_primary', 'short_including_fallbacks',
                              'long_primary', 'long_including_fallbacks'})

    def test_the_window_errors_reported_in_the_statistics_are_absolute(self):
        records = two_origin_records(days=2)
        for record in records:
            for cell in record['leads'].values():
                cell['methods']['nwp_raw']['pv_power_kw'] = 96.0   # signed error -4, absolute 4
        short = pipeline.statistics(records, rule())['window_mae']['pv_power_kw']['short']
        self.assertAlmostEqual(short['nwp_raw'], 4.0)
        self.assertAlmostEqual(short['nwp_corrected'], 2.0)

    def test_daily_differences_leave_fallbacks_out(self):
        daily = pipeline.statistics(design_with_one_fallback(), rule())['daily']['pv_power_kw']
        self.assertEqual(len(daily), 2)
        self.assertTrue(all(abs(value + 2.0) < 1e-9 for value in daily['difference']))


if __name__ == '__main__':
    unittest.main()
