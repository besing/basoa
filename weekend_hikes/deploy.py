"""Single-instance pilot startup: migrate successfully, then replace with Gunicorn."""
import os
import subprocess
import sys


def main():
    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], check=True)
    os.execvp("gunicorn", [
        "gunicorn", "weekend_hikes.wsgi:application",
        "--bind", f"0.0.0.0:{os.environ.get('PORT', '8000')}",
        "--workers", "2", "--threads", "2", "--timeout", "60",
        "--access-logfile", "-", "--error-logfile", "-",
    ])


if __name__ == "__main__":
    main()
