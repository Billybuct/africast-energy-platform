"""The verdict: three words, and no way to say "supported" on thin evidence."""
import unittest

from .support import shipped_rule, test_rule
from fengyun_validation import verdict


def block(difference, low, high, pairs=400, days=12):
    return {'difference': difference, 'interval': [low, high], 'pairs': pairs, 'days': days,
            'mae_candidate': 20.0, 'mae_baseline': 20.0 - difference, 'skill_score': 0.0}


def evidence(primary=None, secondary=None, days=12, origins=30):
    return {'independent_days': days, 'origins_with_candidate': origins,
            'primary': primary or block(-1.0, -1.6, -0.4),
            'secondary': secondary or block(-0.2, -0.4, -0.05)}


class VerdictTests(unittest.TestCase):
    def rule(self):
        return test_rule()

    def test_supported_when_every_condition_holds(self):
        result = verdict.evaluate(self.rule(), evidence())
        self.assertEqual(result['verdict'], verdict.SUPPORTED)
        names = [check['name'] for check in result['checks']]
        self.assertIn('primary_interval_below_zero', names)
        self.assertIn('secondary_window_not_worse', names)
        self.assertTrue(all(check['passed'] for check in result['checks']))

    def test_not_supported_when_the_interval_touches_zero(self):
        result = verdict.evaluate(self.rule(), evidence(primary=block(-0.4, -1.0, 0.2)))
        self.assertEqual(result['verdict'], verdict.NOT_SUPPORTED)
        self.assertIn('below zero', ' '.join(result['reasons']))

    def test_not_supported_when_the_long_window_gets_worse(self):
        result = verdict.evaluate(self.rule(), evidence(secondary=block(0.5, 0.1, 0.9)))
        self.assertEqual(result['verdict'], verdict.NOT_SUPPORTED)
        self.assertTrue(any('48-hour window gets worse' in reason for reason in result['reasons']))

    def test_insufficient_evidence_below_the_day_floor(self):
        result = verdict.evaluate(self.rule(), evidence(days=2))
        self.assertEqual(result['verdict'], verdict.INSUFFICIENT)
        self.assertTrue(result['checks'][0]['name'] == 'independent_days')
        self.assertFalse(result['checks'][0]['passed'])

    def test_insufficient_evidence_never_becomes_supported(self):
        """Even a beautiful interval must not produce "supported" when the floors are not met."""
        result = verdict.evaluate(self.rule(), evidence(primary=block(-9.0, -10.0, -8.0), days=1))
        self.assertEqual(result['verdict'], verdict.INSUFFICIENT)

    def test_too_few_pairs_is_insufficient(self):
        result = verdict.evaluate(self.rule(), evidence(primary=block(-1.0, -2.0, -0.5, pairs=5)))
        self.assertEqual(result['verdict'], verdict.INSUFFICIENT)

    def test_too_few_origins_with_the_candidate_is_insufficient(self):
        result = verdict.evaluate(self.rule(), evidence(origins=1))
        self.assertEqual(result['verdict'], verdict.INSUFFICIENT)
        self.assertTrue(any('origin' in reason for reason in result['reasons']))

    def test_the_shipped_rule_needs_ten_days_and_twenty_origins(self):
        rule = shipped_rule()
        good_primary = block(-1.0, -1.5, -0.5, pairs=200)
        good_secondary = block(-0.1, -0.2, -0.05, pairs=250)
        self.assertEqual(verdict.evaluate(rule, evidence(days=9, origins=30, primary=good_primary,
                                                         secondary=good_secondary))['verdict'], verdict.INSUFFICIENT)
        self.assertEqual(verdict.evaluate(rule, evidence(days=10, origins=19, primary=good_primary,
                                                         secondary=good_secondary))['verdict'], verdict.INSUFFICIENT)
        self.assertEqual(verdict.evaluate(rule, evidence(days=10, origins=20, primary=good_primary,
                                                         secondary=good_secondary))['verdict'], verdict.SUPPORTED)

    def test_every_verdict_has_a_headline(self):
        for word in (verdict.SUPPORTED, verdict.NOT_SUPPORTED, verdict.INSUFFICIENT):
            self.assertTrue(verdict.headline(word))

    def test_the_supported_headline_says_supported(self):
        text = verdict.headline(verdict.SUPPORTED)
        self.assertIn('is supported', text)
        self.assertNotIn('not supported', text)

    def test_the_three_headlines_are_different_sentences(self):
        sentences = [verdict.headline(word) for word in (verdict.SUPPORTED, verdict.NOT_SUPPORTED,
                                                         verdict.INSUFFICIENT)]
        self.assertEqual(len(set(sentences)), 3)
        self.assertNotEqual(verdict.headline(verdict.SUPPORTED), verdict.headline(verdict.NOT_SUPPORTED))

    def test_checks_are_described_in_plain_words(self):
        result = verdict.evaluate(self.rule(), evidence())
        for check in result['checks']:
            self.assertTrue(check['detail'])
            self.assertIsInstance(check['passed'], bool)


if __name__ == '__main__':
    unittest.main()
