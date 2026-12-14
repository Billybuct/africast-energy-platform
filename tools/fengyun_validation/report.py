"""Writing the artefacts of a run: JSON, two CSV files, a Markdown report and the plots.

No wall-clock timestamp is written anywhere, so two runs on the same inputs produce byte-identical
files; ``tests/test_report.py`` relies on that. A synthetic run carries the word SYNTHETIC in the
file names' banner lines, in the JSON flag, in the Markdown banner and in every plot title.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import png

BANNER = 'SYNTHETIC DATA - produced by a generator with a known truth, says nothing about the real atmosphere'


def _fmt(value, digits=3):
    if value is None:
        return 'not available'
    if isinstance(value, float) and not np.isfinite(value):
        return 'not available'
    if isinstance(value, float):
        if abs(value) >= 1000 or (abs(value) < 1e-3 and value != 0):
            return f'{value:.4g}'
        return f'{value:.{digits}f}'
    return str(value)


def _signed(value, digits=3):
    text = _fmt(value, digits)
    return text if text in ('not available',) or text.startswith('-') else '+' + text


def jsonable(value):
    """Replace anything JSON cannot carry (NaN, infinities, numpy scalars) by a plain value."""
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if isinstance(value, (bool, str)) or value is None:
        return value
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if np.isfinite(number) else None
    if isinstance(value, (int,)):
        return value
    return str(value)


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(jsonable(payload), indent=2, ensure_ascii=False, allow_nan=False)
    path.write_text(text + '\n', encoding='utf-8', newline='\n')
    return path


def write_csv(path, frame):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, float_format='%.6g', lineterminator='\n', encoding='utf-8')
    return path


def input_table(inputs):
    """Group long input lists so the report stays readable; the JSON carries every hash."""
    if len(inputs) <= 20:
        return [(name, inputs[name]) for name in sorted(inputs)]
    groups = {}
    for name, digest in inputs.items():
        group = name.split('/')[0]
        groups.setdefault(group, []).append((name, digest))
    rows = []
    for group in sorted(groups):
        entries = sorted(groups[group])
        combined = hashlib.sha256(''.join(f'{name}:{digest}\n' for name, digest in entries).encode('utf-8')).hexdigest()
        rows.append((f'{group} ({len(entries)} file(s))', combined))
    return rows


def _method_table(per_lead, methods):
    lines = [f'| lead (h) | pairs | ' + ' | '.join(methods) + ' |',
             '|' + '---|' * (len(methods) + 2)]
    for row in per_lead:
        if int(row['pairs']) == 0:
            continue
        cells = ' | '.join(_fmt(row[method]) for method in methods)
        lines.append(f"| {row['lead']} | {row['pairs']} | {cells} |")
    return '\n'.join(lines)


def _paired_table(paired, baselines):
    lines = ['| baseline | window | pairs | days | MAE candidate | MAE baseline | difference | interval | skill score |',
             '|---|---|---|---|---|---|---|---|---|']
    for baseline in baselines:
        for window, key in (('1-6 h', 'short_primary'), ('1-48 h', 'long_primary')):
            block = paired[baseline][key]
            low, high = block['interval']
            lines.append(f"| {baseline} | {window} | {block['pairs']} | {block['days']} | "
                         f"{_fmt(block['mae_candidate'])} | {_fmt(block['mae_baseline'])} | {_signed(block['difference'])} | "
                         f"[{_fmt(low)}, {_fmt(high)}] | {_fmt(block['skill_score'], 4)} |")
    return '\n'.join(lines)


def plots(directory, tables, rule):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    prefix = 'SYNTHETIC - ' if tables['result']['run']['synthetic'] else ''
    for metric, unit, label in (('pv_power_kw', 'kW', 'PV POWER MAE BY LEAD HOUR'),
                                ('radiation_w_m2', 'W/M2', 'RADIATION MAE BY LEAD HOUR')):
        frame = tables['per_lead'][metric]
        series = []
        for method in ('nwp_corrected', 'nwp_raw', 'smart_persistence', 'fengyun_blend'):
            if method not in frame:
                continue
            series.append({'label': method, 'x': frame['lead'].tolist(), 'y': frame[method].tolist(),
                           'color': png.CANDIDATE_COLOR if method == 'fengyun_blend' else png.BASELINE_COLORS[method]})
        path = directory / f'mae_by_lead_{metric}.png'
        png.line_chart(path, series, f'{prefix}{label}', 'FORECAST LEAD IN HOURS', f'MAE IN {unit}')
        written.append(path)

    baseline = rule['primary']['baseline']
    short = rule['windows']['short_leads']
    daily = tables['daily'][rule['primary']['metric']]
    if len(daily):
        series = [{'label': 'difference per day', 'x': list(range(1, len(daily) + 1)),
                   'y': daily['difference'].tolist(), 'color': png.CANDIDATE_COLOR}]
        path = directory / 'paired_difference_by_day.png'
        png.line_chart(path, series,
                       f'{prefix}DAILY PAIRED MAE DIFFERENCE, LEADS {short[0]}-{short[1]} VS {baseline.upper()}',
                       'DAY INDEX', 'MAE DIFFERENCE', horizontal_zero=True)
        written.append(path)

    labels, values, lows, highs = [], [], [], []
    for name in ('nwp_corrected', 'nwp_raw', 'smart_persistence'):
        block = tables['paired'][rule['primary']['metric']][name]['short_primary']
        labels.append(name.replace('_', ' ')[0:18])
        values.append(block['difference'])
        lows.append(block['interval'][0])
        highs.append(block['interval'][1])
    path = directory / 'paired_difference_intervals.png'
    png.bar_chart(path, labels, values, lows, highs,
                  f'{prefix}PAIRED MAE DIFFERENCE, LEADS {short[0]}-{short[1]} (NEGATIVE IS BETTER)',
                  rule['primary']['metric'].upper())
    written.append(path)
    return written


def markdown(bundle, rule, command):
    result = bundle['result']
    run = result['run']
    lines = []
    lines.append('# Fengyun short-term blend: multi-day validation')
    lines.append('')
    if run['synthetic']:
        lines.append(f'> **{BANNER}**')
        lines.append('')
    training = result.get('protocol_overlap') or {}
    if training.get('warning'):
        lines.append(f"> **WARNING - {training['warning']}.**")
        lines.append('> ')
        for item in training.get('overlaps', []):
            lines.append(f"> - `{item['split']}` ({item['kind']}): origins {item['origin_first']} to "
                         f"{item['origin_last']}; overlap {item['overlap_start']} to {item['overlap_end']}, "
                         f"{item['overlap_days']} day(s) - {item['meaning']}")
        lines.append('> ')
        lines.append('> A number computed on those days is not an independent test of the trained baseline, and the '
                     'verdict rests on that baseline.')
        lines.append('')
    elif training.get('overlaps'):
        lines.append(f"> **Note - {training['note']}.**")
        lines.append('> ')
        for item in training.get('overlaps', []):
            lines.append(f"> - `{item['split']}` ({item['kind']}): overlap {item['overlap_start']} to "
                         f"{item['overlap_end']}, {item['overlap_days']} day(s)")
        lines.append('')
    lines.append('## Verdict')
    lines.append('')
    lines.append(f"**`{result['verdict']['verdict']}`** - {result['headline']}")
    lines.append('')
    for reason in result['verdict']['reasons']:
        lines.append(f'- {reason}')
    lines.append('')
    lines.append('| check | passed | detail |')
    lines.append('|---|---|---|')
    for check in result['verdict']['checks']:
        lines.append(f"| {check['name']} | {'yes' if check['passed'] else 'no'} | {check['detail']} |")
    lines.append('')

    lines.append('## What was run')
    lines.append('')
    lines.append(f"- mode: **{run['mode']}** ({'synthetic generator' if run['synthetic'] else 'real data'})")
    lines.append(f"- data set: {run['case']}")
    lines.append(f"- window: {run['evaluation_window']['start']} to {run['evaluation_window']['end']}, "
                 f"origins every {run['origin_stride_hours']} h")
    lines.append(f"- origins: {run['origins_evaluated']} evaluated of {run['origins_selected']} selected")
    lines.append(f"- code digest of this tool: `{result['tool']['code_digest']}`")
    lines.append(f"- recipe reported by the runtime: `{result['tool']['recipe_version']}`")
    lines.append(f"- command: `{command}`")
    if training.get('checked'):
        lines.append(f"- trained baseline periods: checked against the training manifest "
                     f"(`{Path(training['manifest_path']).name}`, SHA256 `{training.get('manifest_sha256')}`); "
                     f"{training['overlapping_days']} day(s) of the window overlap a recorded period")
    else:
        lines.append(f"- trained baseline periods: not checked - {training.get('note')}")
    lines.append('')

    lines.append('## Decision rule (frozen with the hash below; awaits the project lead)')
    lines.append('')
    primary, secondary = rule['primary'], rule['secondary']
    lines.append(f"- rule file: `{Path(rule['rule_path']).name}`, SHA256 `{rule['rule_sha256']}`")
    lines.append(f"- registered on {rule['registered_on']}, status: {rule['status']}")
    lines.append(f"- primary: paired MAE difference of **{primary['metric']}**, leads "
                 f"{primary['window_lead_hours'][0]}-{primary['window_lead_hours'][1]}, against **{primary['baseline']}**; "
                 f"the {int(primary['confidence_level'] * 100)} % interval must lie entirely below zero")
    lines.append(f"- secondary: leads {secondary['window_lead_hours'][0]}-{secondary['window_lead_hours'][1]} must not get "
                 f"worse than {secondary['tolerance_kw']} {secondary['metric']} on average")
    lines.append(f"- evidence floor: at least {rule['minimum_independent_days']} independent days, "
                 f"{rule['minimum_origins_with_candidate']} origins where the candidate was used, "
                 f"{rule['minimum_pairs_short_window']} and {rule['minimum_pairs_long_window']} paired observations")
    lines.append(f"- interval: block bootstrap by day, {rule['bootstrap']['resamples']} resamples, seed "
                 f"{rule['bootstrap']['seed']}")
    lines.append('- status of this rule: it is a **proposal**. It was amended during development, it must be frozen '
                 'again before the first real Fengyun verdict, and the project lead has to approve it.')
    lines.append('')
    if rule.get('statement_en'):
        lines.append(f"> {rule['statement_en']}")
        lines.append('')
    if rule.get('amendment_history'):
        lines.append('Amendments recorded in the rule file:')
        lines.append('')
        for entry in rule['amendment_history']:
            lines.append(f"- {entry['date']}: {entry['change']}")
        lines.append('')

    lines.append('## Inputs and their SHA256')
    lines.append('')
    lines.append('| input | SHA256 |')
    lines.append('|---|---|')
    for name, digest in input_table(result['inputs']):
        lines.append(f'| {name} | `{digest}` |')
    lines.append('')
    lines.append('The complete list, file by file, is in `result.json` under `inputs`.')
    lines.append('')

    data = result['data']
    lines.append('## Data actually used')
    lines.append('')
    lines.append(f"- origins where the candidate used satellite samples: {data['origins_with_candidate']}")
    lines.append(f"- origins that fell back: {data['origins_with_fallback']}")
    if data['fallback_reasons']:
        lines.append('- fallback reasons: ' + ', '.join(f'{name}: {count}' for name, count in sorted(data['fallback_reasons'].items())))
    if data['skipped_origins']:
        lines.append('- origins that could not be evaluated: ' +
                     ', '.join(f'{name}: {count}' for name, count in sorted(data['skipped_origins'].items())))
    lines.append(f"- independent days: {data['independent_days_short_window']} in leads 1-6, "
                 f"{data['independent_days_long_window']} in leads 1-48, "
                 f"{data['independent_days_with_candidate']} with the candidate used")
    lines.append(f"- samples visible in the per-origin view, mean: "
                 f"{_fmt(data['samples_visible_per_origin_mean'], 2)}; samples the recipe actually used, mean: "
                 f"{_fmt(data['samples_used_per_origin_mean'], 2)}")
    lines.append(f"- mean blend weight at lead 1: {_fmt(data['mean_weight_lead_1'], 4)}")
    lines.append('- hours filled because a baseline had no value: ' +
                 ', '.join(f'{name}: {count}' for name, count in sorted(data['filled_hours'].items())))
    lines.append('')

    for metric, title in (('pv_power_kw', 'PV power'), ('radiation_w_m2', 'Radiation')):
        unit = 'kW' if metric == 'pv_power_kw' else 'W/m2'
        lines.append(f'## {title} error per lead')
        lines.append('')
        lines.append(f'Mean absolute error in {unit}, per forecast lead, over the pairs kept by the rule: the reference '
                     f'value must be at least {rule["windows"]["minimum_reference"][metric]} {unit}. Leads with no usable '
                     f'pair are omitted from the table and are listed in `per_lead_mae.csv`.')
        lines.append('')
        table = _method_table(result['metrics'][metric]['per_lead'],
                              ('nwp_corrected', 'nwp_raw', 'smart_persistence', 'fengyun_blend'))
        lines.append(table)
        lines.append('')
        lines.append(f'![MAE by lead](plots/mae_by_lead_{metric}.png)')
        lines.append('')

    lines.append('## Paired differences')
    lines.append('')
    lines.append('Candidate minus baseline, on the same origins and the same hours; negative means the candidate is '
                 'better. Origins where the candidate fell back are excluded here (see the sensitivity analysis in '
                 '`result.json`).')
    lines.append('')
    lines.append(_paired_table(result['metrics']['pv_power_kw']['paired'], ('nwp_corrected', 'nwp_raw', 'smart_persistence')))
    lines.append('')
    sensitivity = result['metrics'][rule['primary']['metric']]['paired'][rule['primary']['baseline']]
    lines.append('### Fallback sensitivity')
    lines.append('')
    lines.append('The same test with the origins where the candidate fell back kept in as an exactly zero difference. '
                 'If the two rows disagree, the verdict depends on how many origins fell back, which is worth knowing.')
    lines.append('')
    lines.append('| basis | window | pairs | difference | interval |')
    lines.append('|---|---|---|---|---|')
    for label, key in (('candidate used only', 'short_primary'), ('fallbacks counted as zero', 'short_including_fallbacks'),
                       ('candidate used only, 1-48 h', 'long_primary'), ('fallbacks counted as zero, 1-48 h',
                                                                       'long_including_fallbacks')):
        block = sensitivity[key]
        lines.append(f"| {label} | {'1-6 h' if 'short' in key else '1-48 h'} | {block['pairs']} | "
                     f"{_signed(block['difference'])} | [{_fmt(block['interval'][0])}, {_fmt(block['interval'][1])}] |")
    lines.append('')
    lines.append('![paired difference](plots/paired_difference_intervals.png)')
    lines.append('')
    daily = bundle['daily'][rule['primary']['metric']]
    if len(daily):
        lines.append('![difference per day](plots/paired_difference_by_day.png)')
    else:
        lines.append('_Daily paired-difference plot omitted because this run contains no eligible paired days._')
    lines.append('')

    lines.append('## What this result does and does not say')
    lines.append('')
    if run['synthetic']:
        lines.append('- Every number above comes from the synthetic generator, not from Fengyun and not from Praslin. It '
                     'shows that the pipeline can reach the correct verdict when it is known in advance; it says nothing '
                     'about the real skill of the blend.')
    else:
        lines.append('- The numbers come from real station observations and the real GFS archive.')
        if data['origins_with_candidate']:
            lines.append('- The real satellite samples were used through the registry supplied for this run; the skill '
                         'statement is limited to the days present in that registry.')
        else:
            lines.append('- No satellite sample was available, so this is a **baseline pipeline on real data** only. It '
                         'proves the data handling, not the blend.')
            lines.append('- Because every origin fell back, the candidate column in the tables above is **identical to '
                         '`nwp_corrected` by construction**. It is not a measurement of the blend, and the errors of the '
                         'other baselines say nothing about the blend either - they describe the baselines only.')
    lines.append('- Sample availability is an assumption (product creation plus thirty minutes), not a receipt log; the '
                 'causality check is only as good as that assumption.')
    lines.append('- The verdict is the output of one frozen rule on one data set. It is not a proof and it is not '
                 'transferable to other sites.')
    if (result.get('protocol_overlap') or {}).get('affects_independence'):
        lines.append('- The evaluation window overlaps days the trained baseline was fitted or selected on, so the '
                     'comparison against `nwp_corrected` is not independent on those days.')
    lines.append('')
    lines.append('## Notes')
    lines.append('')
    for note in result['notes']:
        lines.append(f'- {note}')
    lines.append('')
    return '\n'.join(lines)


def write_all(directory, bundle, rule, command):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    written.append(write_json(directory / 'result.json', bundle['result']))
    written.append(write_csv(directory / 'per_origin.csv', bundle['per_origin']))
    for metric in ('pv_power_kw', 'radiation_w_m2'):
        written.append(write_csv(directory / f'per_origin_lead_{metric}.csv', bundle['tables'][metric]))
    written.append(write_csv(directory / 'per_lead_mae.csv', _per_lead_frame(bundle)))
    for path in plots(directory / 'plots', bundle, rule):
        written.append(path)
    report = markdown(bundle, rule, command)
    path = directory / 'report.md'
    path.write_text(report + '\n', encoding='utf-8', newline='\n')
    written.append(path)
    return written


def _per_lead_frame(bundle):
    frames = []
    for metric in ('pv_power_kw', 'radiation_w_m2'):
        frame = bundle['per_lead'][metric].copy()
        frame.insert(0, 'metric', metric)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)
