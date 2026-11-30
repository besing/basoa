"""Failure checks on a disposable, already-running combined test container."""
import argparse
import json
import subprocess
import time


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True).strip()


def ready(name):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        result = subprocess.run(['docker', 'exec', name, 'python', '-c',
            "import urllib.request; urllib.request.urlopen('http://127.0.0.1:10000/live/',timeout=3).close()"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode == 0:
            return
        time.sleep(.5)
    raise AssertionError('Container did not become ready')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('container', help='Disposable local combined test container only')
    name = parser.parse_args().container
    docker('update', '--cpus', '1', name)
    for executable in ['node', 'gunicorn', 'caddy']:
        ready(name)
        script = """import os,signal
from pathlib import Path
for path in Path('/proc').glob('[0-9]*/cmdline'):
    try: args=path.read_bytes().split(b'\\0')
    except OSError: continue
    if any(arg.rsplit(b'/',1)[-1] == %r for arg in args[:2]):
        os.kill(int(path.parent.name),signal.SIGKILL)
        break
else: raise RuntimeError('Required process not found')
""" % executable.encode()
        docker('exec', name, 'python', '-c', script)
        assert docker('wait', name) == '1', executable
        print(json.dumps(dict(process=executable, failure_propagated=True)), flush=True)
        docker('start', name)
    ready(name)
    start = time.monotonic()
    docker('stop', '--time', '25', name)
    assert docker('inspect', '--format', '{{.State.ExitCode}}', name) == '0'
    print(json.dumps(dict(sigterm_exit=0, seconds=round(time.monotonic()-start, 2))), flush=True)


if __name__ == '__main__':
    main()
