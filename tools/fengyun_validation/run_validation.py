"""Run the Fengyun multi-day validation with one command.

Examples (see ``docs/fengyun-validation-guide.md``):

    python tools/fengyun_validation/run_validation.py synthetic --out artifacts/validation-examples/synthetic-helpful
    python tools/fengyun_validation/run_validation.py real --start 2026-05-01T00:00:00Z --end 2026-06-30T00:00:00Z \
        --out artifacts/validation-examples/real-baseline
"""
import sys
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fengyun_validation.cli import main  # noqa: E402

if __name__ == '__main__':
    raise SystemExit(main())
