"""Mutation checks: change the tool on purpose and make sure a test notices.

For every mutation below the source file is edited in place, the listed test modules are run, and the
file is restored from memory. A mutation that no test notices is a gap in the tests; such a survivor
is reported instead of being quietly dropped. The result is written as JSON and printed as a table.

Nothing here is committed as a change: the files are restored byte for byte and their SHA256 is
checked afterwards.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parent
TOOLS_DIR = TOOL_ROOT.parent

REGISTRY_TESTS = ['fengyun_validation.tests.test_registry']
METRICS_TESTS = ['fengyun_validation.tests.test_metrics']
VERDICT_TESTS = ['fengyun_validation.tests.test_verdict']
CONFIG_TESTS = ['fengyun_validation.tests.test_config']
PIPELINE_TESTS = ['fengyun_validation.tests.test_pipeline']
SYNTHETIC_TESTS = ['fengyun_validation.tests.test_synthetic']
REPORT_TESTS = ['fengyun_validation.tests.test_report']
PNG_TESTS = ['fengyun_validation.tests.test_png']
STATISTICS_TESTS = ['fengyun_validation.tests.test_statistics']
PROTOCOL_TESTS = ['fengyun_validation.tests.test_protocol']

MUTATIONS = [
    {'id': 'causality-leak-check-removed', 'file': 'registry.py',
     'old': "        if known_before_origin and times['observation_end_utc'] > origin:",
     'new': "        if False:",
     'tests': REGISTRY_TESTS, 'expects': 'a leaked sample must be refused'},
    {'id': 'trace-observation-end-check-removed', 'file': 'registry.py',
     'old': "        if require_causal and times['observation_end_utc'] > origin:",
     'new': "        if False:",
     'tests': REGISTRY_TESTS, 'expects': 'a used sample whose observation ends after the origin must be refused by the trace check on its own'},
    {'id': 'availability-boundary-off-by-one', 'file': 'registry.py',
     'old': "        if times['available_time_assumed'] > origin:",
     'new': "        if times['available_time_assumed'] >= origin:",
     'tests': REGISTRY_TESTS, 'expects': 'a sample available exactly at the origin must stay usable'},
    {'id': 'duplicate-conflict-check-removed', 'file': 'registry.py',
     'old': "                if samples[key].get('sha256') != sample.get('sha256'):",
     'new': "                if False:",
     'tests': REGISTRY_TESTS, 'expects': 'two different samples with one start must be refused'},
    {'id': 'pixel-disagreement-check-removed', 'file': 'registry.py',
     'old': "            if pixel is not None and document_pixel != pixel:",
     'new': "            if False:",
     'tests': REGISTRY_TESTS, 'expects': 'registries of different grid cells must not be merged'},
    {'id': 'secondary-condition-dropped', 'file': 'verdict.py',
     'old': "    verdict = SUPPORTED if (primary_passed and secondary_passed) else NOT_SUPPORTED",
     'new': "    verdict = SUPPORTED if primary_passed else NOT_SUPPORTED",
     'tests': VERDICT_TESTS, 'expects': 'a worse 48-hour window must block "supported"'},
    {'id': 'insufficient-replaced-by-negative', 'file': 'verdict.py',
     'old': "        return {'verdict': INSUFFICIENT, 'checks': checks,",
     'new': "        return {'verdict': NOT_SUPPORTED, 'checks': checks,",
     'tests': VERDICT_TESTS + PIPELINE_TESTS, 'expects': 'thin evidence must stay an open question'},
    {'id': 'day-floor-off-by-one', 'file': 'verdict.py',
     'old': "        _check('independent_days', days >= rule['minimum_independent_days'],",
     'new': "        _check('independent_days', days > rule['minimum_independent_days'],",
     'tests': VERDICT_TESTS, 'expects': 'the day floor must be inclusive'},
    {'id': 'interval-ignored', 'file': 'verdict.py',
     'old': ("    primary_passed = bool(high < 0.0) if rule['primary']['require_interval_below_zero'] "
             "else bool(primary['difference'] < 0)"),
     'new': "    primary_passed = bool(primary['difference'] < 0)",
     'tests': VERDICT_TESTS, 'expects': 'the whole interval must lie below zero, not only the point estimate'},
    {'id': 'difference-sign-swapped', 'file': 'metrics.py',
     'old': "    difference = mae_candidate - mae_baseline",
     'new': "    difference = mae_baseline - mae_candidate",
     'tests': METRICS_TESTS + VERDICT_TESTS, 'expects': 'a negative difference must mean the candidate is better'},
    {'id': 'window-loses-its-last-lead', 'file': 'metrics.py',
     'old': "    return list(range(first, last + 1))",
     'new': "    return list(range(first, last))",
     'tests': METRICS_TESTS, 'expects': 'lead 6 belongs to the 1-6 window'},
    {'id': 'fallback-filter-ignored', 'file': 'metrics.py',
     'old': ("    subset = table[table['lead'].isin(leads) & table[candidate].notna() & table[baseline].notna()]\n"
             "    if not include_fallbacks:\n        subset = subset[subset['candidate_used']]\n"
             "    if subset.empty:\n"
             "        return {'pairs': 0, 'days': 0,"),
     'new': ("    subset = table[table['lead'].isin(leads) & table[candidate].notna() & table[baseline].notna()]\n"
             "    if False:\n        subset = subset[subset['candidate_used']]\n"
             "    if subset.empty:\n"
             "        return {'pairs': 0, 'days': 0,"),
     'tests': METRICS_TESTS, 'expects': 'fallback origins are not part of the primary test'},
    {'id': 'reference-floor-inverted', 'file': 'metrics.py',
     'old': "    keep = table[table['truth'] >= float(minimum)]",
     'new': "    keep = table[table['truth'] <= float(minimum)]",
     'tests': METRICS_TESTS, 'expects': 'night hours are removed, not kept'},
    {'id': 'coverage-second-condition-dropped', 'file': 'metrics.py',
     'old': "    keep &= set(long_counts[long_counts >= rule['windows']['minimum_lead_coverage_long']].index)",
     'new': "    keep &= set(long_counts.index)",
     'tests': METRICS_TESTS, 'expects': 'an origin needs enough leads in both windows'},
    {'id': 'independent-days-ignores-candidate', 'file': 'metrics.py',
     'old': "    if candidate_used_only:\n        subset = subset[subset['candidate_used']]",
     'new': "    if False:\n        subset = subset[subset['candidate_used']]",
     'tests': METRICS_TESTS, 'expects': 'days are counted only where the candidate was used'},
    {'id': 'trace-verification-removed', 'file': 'pipeline.py',
     'old': "    registry.check_trace(trace, origin)",
     'new': "    trace = trace",
     'tests': PIPELINE_TESTS, 'expects': 'a trace naming a future sample stops the run'},
    {'id': 'daytime-filter-removed', 'file': 'pipeline.py',
     'old': "        if not np.isfinite(clear) or clear < clear_minimum:",
     'new': "        if not np.isfinite(clear):",
     'tests': PIPELINE_TESTS, 'expects': 'origins are daytime origins'},
    {'id': 'candidate-count-inflated', 'file': 'pipeline.py',
     'old': "    origins_with_candidate = sum(1 for record in records if record['candidate_used'])",
     'new': "    origins_with_candidate = len(records)",
     'tests': PIPELINE_TESTS, 'expects': 'fallbacks are counted, not hidden'},
    {'id': 'unknown-config-field-accepted', 'file': 'config.py',
     'old': "    if unknown:",
     'new': "    if False:",
     'tests': CONFIG_TESTS, 'expects': 'a typo in the rule is refused'},
    {'id': 'window-order-check-relaxed', 'file': 'config.py',
     'old': "    if not 1 <= first <= last <= 48:",
     'new': "    if not 1 <= first <= 48:",
     'tests': CONFIG_TESTS, 'expects': 'a window must be ordered'},
    {'id': 'sample-bias-ignored', 'file': 'synthetic.py',
     'old': "            measured = float(np.clip(kt[index] + resolved['sample_bias']",
     'new': "            measured = float(np.clip(kt[index] + 0.0 * resolved['sample_bias']",
     'tests': SYNTHETIC_TESTS, 'expects': 'the bias knob reaches the samples'},
    {'id': 'samples-only-on-the-hour', 'file': 'synthetic.py',
     'old': "        positions = timeline.get_indexer(pd.DatetimeIndex(starts).floor('h'))",
     'new': "        positions = timeline.get_indexer(pd.DatetimeIndex(starts))",
     'tests': SYNTHETIC_TESTS, 'expects': 'a sample every fifteen minutes is generated'},
    {'id': 'synthetic-banner-dropped', 'file': 'report.py',
     'old': "        lines.append(f'> **{BANNER}**')",
     'new': "        lines.append('')",
     'tests': REPORT_TESTS, 'expects': 'a synthetic report is labelled'},
    {'id': 'nan-passes-into-json', 'file': 'report.py',
     'old': "        return number if np.isfinite(number) else None",
     'new': "        return number",
     'tests': REPORT_TESTS, 'expects': 'no NaN reaches a JSON file'},
    {'id': 'temperature-and-wind-swapped', 'file': 'forecasts.py',
     'old': ("    temperature = np.repeat(np.asarray(temperature48, dtype=float), 4)\n"
             "    wind = np.repeat(np.asarray(wind48, dtype=float), 4)"),
     'new': ("    temperature = np.repeat(np.asarray(wind48, dtype=float), 4)\n"
             "    wind = np.repeat(np.asarray(temperature48, dtype=float), 4)"),
     'tests': PIPELINE_TESTS, 'expects': 'the power conversion matches the frozen runtime'},
    {'id': 'missing-radiation-mask-removed', 'file': 'forecasts.py',
     'old': "    mean[hours_missing] = np.nan",
     'new': "    mean = mean + 0 * hours_missing",
     'tests': PIPELINE_TESTS, 'expects': 'hours without a reference value stay missing'},
    {'id': 'font-width-wrong', 'file': 'png.py',
     'old': "        return len(str(message)) * 6 * scale",
     'new': "        return len(str(message)) * 5 * scale",
     'tests': PNG_TESTS, 'expects': 'text is measured with the advance width of the font'},
    {'id': 'primary-block-includes-fallbacks', 'file': 'pipeline.py',
     'old': "                'short_primary': _paired_block(table, rule, short, baseline, include_fallbacks=False),",
     'new': "                'short_primary': _paired_block(table, rule, short, baseline, include_fallbacks=True),",
     'tests': STATISTICS_TESTS, 'expects': 'fallback origins stay out of the primary test'},
    {'id': 'upper-interval-clipped-to-the-maximum', 'file': 'metrics.py',
     'old': "    low, high = np.percentile(statistics, [alpha * 100.0, (1.0 - alpha) * 100.0])",
     'new': "    low, high = np.percentile(statistics, [alpha * 100.0, 100.0])",
     'tests': METRICS_TESTS, 'expects': 'the upper bound is the 97.5 % point, not the worst resample'},
    {'id': 'last-day-never-drawn', 'file': 'metrics.py',
     'old': "    draws = rng.integers(0, count, size=(int(resamples), count))",
     'new': "    draws = rng.integers(0, count - 1, size=(int(resamples), count))",
     'tests': METRICS_TESTS, 'expects': 'every day can be drawn by the bootstrap'},
    {'id': 'window-mae-uses-signed-errors', 'file': 'metrics.py',
     'old': ("    if not include_fallbacks:" + chr(10) + "        subset = subset[subset['candidate_used']]" + chr(10) + "    values = subset[method].abs().dropna()"),
     'new': ("    if not include_fallbacks:" + chr(10) + "        subset = subset[subset['candidate_used']]" + chr(10) + "    values = subset[method].dropna()"),
     'tests': METRICS_TESTS + STATISTICS_TESTS, 'expects': 'an error is scored by its size, not by its sign'},
    {'id': 'supported-headline-swapped', 'file': 'verdict.py',
     'old': "    return {'supported': 'the short-term blend is supported by this data',",
     'new': "    return {'supported': 'the short-term blend is not supported by this data',",
     'tests': VERDICT_TESTS, 'expects': 'each verdict has its own sentence'},
    {'id': 'training-overlap-dropped', 'file': 'pipeline.py',
     'old': "        'protocol_overlap': training,",
     'new': "        'protocol_overlap': {**training, 'overlaps': [], 'warning': None},",
     'tests': PROTOCOL_TESTS, 'expects': 'the overlap with the trained model periods reaches the result'},
]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_tests(modules, timeout):
    finished = subprocess.run([sys.executable, '-m', 'unittest', *modules], cwd=str(TOOLS_DIR),
                              capture_output=True, text=True, timeout=timeout)
    return finished.returncode, (finished.stderr or '')[-4000:]


def apply_mutation(mutation):
    """Edit the file in place; returns the path and the exact bytes needed to restore it."""
    path = TOOL_ROOT / mutation["file"]
    original_bytes = path.read_bytes()
    original = original_bytes.decode("utf-8")
    old, new = mutation["old"], mutation["new"]
    if chr(13) + chr(10) in original:
        old = old.replace(chr(10), chr(13) + chr(10))
        new = new.replace(chr(10), chr(13) + chr(10))
    if original.count(old) != 1:
        raise SystemExit("mutation " + mutation["id"] + ": the source text occurs " + str(original.count(old)) +
                         " times, expected once in " + mutation["file"])
    path.write_bytes(original.replace(old, new).encode("utf-8"))
    return path, original_bytes


def main(argv=None):
    parser = argparse.ArgumentParser(description='Run the mutation checks of the validation tool.')
    parser.add_argument('--only', nargs='*', default=None, help='run only these mutation ids')
    parser.add_argument('--output', type=Path,
                        default=Path(tempfile.gettempdir()) / 'fengyun_validation_mutation_results.json')
    parser.add_argument('--timeout', type=int, default=900)
    args = parser.parse_args(argv)

    selected = [mutation for mutation in MUTATIONS if not args.only or mutation['id'] in args.only]
    records = []
    for mutation in selected:
        path = TOOL_ROOT / mutation['file']
        before = digest(path)
        path, original_bytes = apply_mutation(mutation)
        try:
            code, output = run_tests(mutation['tests'], args.timeout)
        finally:
            path.write_bytes(original_bytes)
        if digest(path) != before:
            raise SystemExit(f"mutation {mutation['id']}: the file was not restored")
        caught = code != 0
        records.append({'id': mutation['id'], 'file': mutation['file'], 'caught': caught,
                        'expects': mutation['expects'], 'tests': mutation['tests'],
                        'failure_excerpt': '' if caught else output[-800:]})
        print(f"{'caught  ' if caught else 'SURVIVED'} {mutation['id']:<44} {mutation['file']}", flush=True)

    caught = sum(1 for record in records if record['caught'])
    summary = {'mutations': len(records), 'caught': caught, 'survivors': len(records) - caught,
               'records': records}
    args.output.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f'\n{caught} of {len(records)} mutations were caught by the tests; written to {args.output}')
    for record in records:
        if not record['caught']:
            print(f"  survivor: {record['id']} ({record['expects']})")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
