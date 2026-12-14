"""Create this handoff package's local Python environment."""
from pathlib import Path
import subprocess
import sys
import time
import venv

root = Path(__file__).resolve().parents[1]
supported_versions = {(3, 12), (3, 13)}
if sys.version_info[:2] not in supported_versions:
    raise SystemExit(
        'Use Python 3.12 or 3.13. Current executable: ' + sys.executable
    )
target = root / '.venv'
python = target / 'Scripts' / 'python.exe'
if not python.exists():
    print('Creating local environment...', flush=True)
    venv.EnvBuilder(with_pip=True).create(target)
check = subprocess.run(
    [str(python), '-c',
     'import sys; raise SystemExit(0 if sys.version_info[:2] in ((3, 12), (3, 13)) else 1)'],
    check=False,
)
if check.returncode:
    raise SystemExit(
        'The existing .venv uses an unsupported Python version. '
        'Rename or remove .venv, then run start-system.cmd again.'
    )
base_install_command = [
    str(python), '-m', 'pip', 'install',
    '--prefer-binary', '--timeout', '120', '--retries', '10',
    '-r', str(root / 'requirements.txt'),
]
install_commands = [
    base_install_command + [
        '--index-url', 'https://pypi.tuna.tsinghua.edu.cn/simple'
    ],
    base_install_command,
]
for attempt, install_command in enumerate(install_commands, start=1):
    result = subprocess.run(install_command, check=False)
    if result.returncode == 0:
        break
    if attempt == len(install_commands):
        raise SystemExit('Dependency installation failed with both package sources.')
    print('Mirror download failed; retrying with the default package source...', flush=True)
    time.sleep(3)
print('Setup finished. Run start-system.cmd or .venv\\Scripts\\python.exe launch.py')
