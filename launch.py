"""Start the local workspace using paths relative to the extracted package."""
from pathlib import Path
import argparse
import os
import sys
import threading
import time
import urllib.request
import webbrowser


def configure(root):
    os.environ['AFRICAST_ENERGY_ROOT'] = str(root / 'research' / 'energy-model')
    os.environ['AFRICAST_ENERGY_PYTHON'] = sys.executable
    os.environ['PYTHONIOENCODING'] = 'utf-8'
    sys.path.insert(0, str(root / 'backend'))


def open_browser_when_ready(url):
    """Open the workspace after the local health endpoint becomes available."""
    for _ in range(60):
        try:
            with urllib.request.urlopen(url + '/api/health', timeout=1) as response:
                if response.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(0.5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--no-browser', action='store_true', help='Do not open the workspace in the default browser')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Port must be between 1 and 65535')
    root = Path(__file__).resolve().parent
    configure(root)
    try:
        import uvicorn
        from server.main import app
    except ImportError as error:
        raise SystemExit('Run start-system.cmd first. Missing dependency: ' + str(error)) from error
    url = f'http://127.0.0.1:{args.port}'
    print(f'AfriCast workspace: {url}', flush=True)
    if not args.no_browser:
        threading.Thread(target=open_browser_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host='127.0.0.1', port=args.port)
