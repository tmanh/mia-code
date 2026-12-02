#!/usr/bin/env python3
"""Start the local workspace without a Terminal window."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parent
PORT = 8765
URL = f'http://localhost:{PORT}'


def ready(port=PORT):
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(f'http://localhost:{port}/api/state', timeout=1) as response:
            state = json.load(response)
        return all(key in state for key in ('csrf', 'sites', 'pins', 'publishing'))
    except Exception:
        return False


def ensure_server(root=ROOT, port=PORT):
    if ready(port):
        return None
    data = Path(os.environ.get('PIN_STUDIO_DATA', str(root / 'data')))
    data.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PORT=str(port))
    with (data / 'launcher.log').open('a') as log:
        process = subprocess.Popen(
            [sys.executable, str(root / 'server.py')], cwd=str(root), env=env,
            stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            start_new_session=True,
        )
    for _ in range(40):
        if ready(port):
            return process
        if process.poll() is not None:
            break
        time.sleep(0.25)
    if process.poll() is None:
        process.terminate()
    raise RuntimeError('Pin Studio could not open. Please ask the person who set it up to check data/launcher.log.')


def main():
    data = Path(os.environ.get('PIN_STUDIO_DATA', str(ROOT / 'data')))
    data.mkdir(parents=True, exist_ok=True)
    # Repeated double-clicks open the same workspace instead of extra servers.
    with (data / 'launcher.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ensure_server()
    subprocess.run(['/usr/bin/open', URL], check=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        subprocess.run([
            '/usr/bin/osascript', '-e',
            'on run argv\ndisplay dialog (item 1 of argv) with title "Pin Studio" buttons {"OK"} default button "OK" with icon caution\nend run',
            str(error),
        ])
        sys.exit(1)
