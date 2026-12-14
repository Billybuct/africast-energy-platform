"""Command line interface: one command per run, no interactive input, no network."""
import argparse
import json
import sys
from pathlib import Path

from . import config, paths, pipeline, report, registry, sources


def _synthetic_case(args):
    overrides = {'days': args.days, 'seed': args.seed, 'training_days': args.training_days,
                 'sample_noise': args.sample_noise, 'sample_bias': args.sample_bias, 'nwp_noise': args.nwp_noise,
                 'missing_truth_fraction': args.missing_truth}
    overrides = {key: value for key, value in overrides.items() if value is not None}
    scenario = {} if args.scenario == 'custom' else dict(sources.synthetic.SCENARIOS[args.scenario])
    merged = dict(scenario, **overrides)
    case = sources.SyntheticCase(**merged)
    return case, f'synthetic scenario {args.scenario}'


def _real_case(args):
    case = sources.RealCase(args.start, args.end, registry_path=args.registry, data_root=args.data_root,
                            model_path=args.model_path)
    return case, f'real window {args.start} to {args.end}'


def _summary(bundle, written):
    result = bundle['result']
    data = result['data']
    primary = result['evidence']['primary']
    print('')
    print(f"verdict: {result['verdict']['verdict']} - {result['headline']}")
    for reason in result['verdict']['reasons']:
        print(f'  reason: {reason}')
    print(f"origins: {data['origins_evaluated']} evaluated, {data['origins_with_candidate']} used samples, "
          f"{data['origins_with_fallback']} fell back")
    print(f"independent days: {data['independent_days_with_candidate']} with the candidate used "
          f"(short window {data['independent_days_short_window']})")
    print(f"paired MAE difference, candidate minus {result['decision_rule']['primary']['baseline']}, "
          f"leads 1-6, PV power: {primary['difference']:.4g} kW "
          f"[{primary['interval'][0]:.4g}, {primary['interval'][1]:.4g}] over {primary['pairs']} pairs")
    print('written:')
    for path in written:
        print(f'  {path}')


def _common(parser):
    parser.add_argument('--config', type=Path, default=paths.CONFIG_PATH, help='pre-registered decision rule')
    parser.add_argument('--out', type=Path, required=True, help='output directory')
    parser.add_argument('--stride-hours', type=int, default=None, help='hours between origins')
    parser.add_argument('--day-limit', type=int, default=None, help='use only the first N days (for quick runs)')
    parser.add_argument('--quiet', action='store_true')
    return parser


def main(argv=None):
    parser = argparse.ArgumentParser(description='Multi-day validation of the Fengyun short-term blend.')
    subparsers = parser.add_subparsers(dest='command', required=True)

    synthetic_parser = _common(subparsers.add_parser('synthetic', help='run on a generated series with a known truth'))
    synthetic_parser.add_argument('--scenario', choices=sorted(sources.synthetic.SCENARIOS) + ['custom'], default='helpful')
    synthetic_parser.add_argument('--days', type=int, default=None)
    synthetic_parser.add_argument('--training-days', type=int, default=None)
    synthetic_parser.add_argument('--seed', type=int, default=None)
    synthetic_parser.add_argument('--sample-noise', type=float, default=None)
    synthetic_parser.add_argument('--sample-bias', type=float, default=None)
    synthetic_parser.add_argument('--nwp-noise', type=float, default=None)
    synthetic_parser.add_argument('--missing-truth', type=float, default=None)

    real_parser = _common(subparsers.add_parser('real', help='run on the real observations and the real GFS archive'))
    real_parser.add_argument('--start', required=True)
    real_parser.add_argument('--end', required=True)
    real_parser.add_argument('--registry', type=Path, default=None,
                             help='registry file or directory; without it only the baselines run')
    real_parser.add_argument('--data-root', type=Path, default=None)
    real_parser.add_argument('--model-path', type=Path, default=None)

    args = parser.parse_args(argv)
    interval = paths.sha256_file(args.config) if args.config.exists() else 'missing'
    rule = config.load(args.config)
    if interval != rule['rule_sha256']:
        print('the decision rule changed while it was being loaded', file=sys.stderr)
        return 2

    try:
        if args.command == 'synthetic':
            case, label = _synthetic_case(args)
        else:
            case, label = _real_case(args)
    except (FileNotFoundError, ValueError, registry.RegistryError) as error:
        print(f'cannot start: {error}', file=sys.stderr)
        return 2

    progress = None if args.quiet else (lambda message: print(message, flush=True))
    try:
        bundle = pipeline.run(case, rule, stride_hours=args.stride_hours, day_limit=args.day_limit, progress=progress)
    except registry.CausalityError as error:
        print(f'refused: {error}', file=sys.stderr)
        return 3
    except (RuntimeError, ValueError, KeyError) as error:
        print(f'run failed: {error}', file=sys.stderr)
        return 2

    command = 'python tools/fengyun_validation/run_validation.py ' + ' '.join(argv if argv is not None else sys.argv[1:])
    command = command.replace('\\', '/')
    written = report.write_all(args.out, bundle, rule, command)
    if not args.quiet:
        print(f'{label}')
        _summary(bundle, written)
    else:
        print(json.dumps({'verdict': bundle['result']['verdict']['verdict'],
                          'origins': bundle['result']['data']['origins_evaluated'],
                          'output': str(args.out)}))
    return 0
