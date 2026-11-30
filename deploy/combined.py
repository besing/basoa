"""PID 1 for the combined service: migrate, supervise, and probe without SQL."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import build_opener, ProxyHandler


class Liveness(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/live/':
            self.send_error(404)
            return
        try:
            opener = build_opener(ProxyHandler({}))
            for port, path in [(8000, '/process-health/'), (4321, '/frontend-health/')]:
                with opener.open(f'http://127.0.0.1:{port}{path}', timeout=1.5) as response:
                    if response.status != 200:
                        raise OSError('Process not ready')
            status, payload = 200, {'processes': 'ready'}
        except Exception:
            status, payload = 503, {'processes': 'unavailable'}
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        # Monitors must use GET, so both applications are actually checked.
        self.send_error(405)

    def log_message(self, *args):
        pass


def main():
    children = []
    stopping = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())
    result = 0
    try:
        # Include migrations in supervision so termination during startup is safe.
        migration = subprocess.Popen([sys.executable, 'manage.py', 'migrate', '--noinput'], start_new_session=True)
        children.append(migration)
        while migration.poll() is None and not stopping.wait(.1):
            pass
        if stopping.is_set():
            return 0
        if migration.returncode:
            return migration.returncode
        children.remove(migration)
        env = dict(os.environ, HOST='127.0.0.1', PORT='4321', NODE_ENV='production',
                   DJANGO_INTERNAL_ORIGIN='http://127.0.0.1:8000')
        commands = [
            (['gunicorn', 'basoa.wsgi:application', '--bind', '127.0.0.1:8000', '--workers', '1',
              '--threads', '4', '--timeout', '60', '--access-logfile', '-', '--error-logfile', '-'], None, None),
            (['node', './dist/server/entry.mjs'], '/app/frontend', env),
            (['caddy', 'run', '--config', '/app/deploy/Caddyfile.render', '--adapter', 'caddyfile'], None, None),
        ]
        for command, cwd, child_env in commands:
            children.append(subprocess.Popen(command, cwd=cwd, env=child_env, start_new_session=True))
        server = ThreadingHTTPServer(('127.0.0.1', 8001), Liveness)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        while not stopping.wait(.2):
            if any(child.poll() is not None for child in children):
                print('Required process exited; stopping service', flush=True)
                result = 1
                break
        server.shutdown()
    finally:
        for child in children:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 20
        for child in children:
            try:
                child.wait(timeout=max(.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
        # Reap any orphaned grandchildren adopted by PID 1.
        try:
            while os.waitpid(-1, os.WNOHANG)[0]:
                pass
        except ChildProcessError:
            pass
    return result


if __name__ == '__main__':
    sys.exit(main())
