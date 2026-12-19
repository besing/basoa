"""Check production database availability and Neon Free plan consumption."""

import argparse
import json
import os
import time
from urllib.request import Request, urlopen

HEALTH_URL = "https://basoa.eu/health/"
PROJECT_URL = "https://console.neon.tech/api/v2/projects/square-cake-43322213"
TRANSFER_LIMIT_BYTES = 5_000_000_000
COMPUTE_LIMIT_SECONDS = 100 * 3600
WARNING_FRACTION = 0.5


def fetch_json(url, timeout, headers=None):
    request = Request(url, headers=headers or {})
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def check_health():
    for attempt in range(2):
        try:
            if fetch_json(HEALTH_URL, timeout=75).get("database") == "ready":
                print("Production database is ready.")
                return True
        except (OSError, ValueError):
            pass
        if attempt == 0:
            time.sleep(30)
    print("Production database is unavailable after two attempts.")
    return False


def check_quota():
    api_key = os.environ.get("NEON_API_KEY")
    if not api_key:
        print("Configure the NEON_API_KEY repository secret.")
        return False

    try:
        project = fetch_json(
            PROJECT_URL, timeout=30, headers={"Authorization": f"Bearer {api_key}"}
        )["project"]
        transfer = project["data_transfer_bytes"]
        compute = project["compute_time_seconds"]
        if not all(isinstance(value, (int, float)) and value >= 0
                   for value in (transfer, compute)):
            raise ValueError("Invalid consumption counters")
    except (OSError, ValueError, KeyError, TypeError):
        print("Unable to read Neon consumption. Check the API credentials and project.")
        return False

    # The repository is public; keep actual consumption figures out of job logs.
    if max(transfer / TRANSFER_LIMIT_BYTES, compute / COMPUTE_LIMIT_SECONDS) >= WARNING_FRACTION:
        print("A Neon quota requires attention. Review usage in the Neon console.")
        return False
    print("Neon consumption is below the warning threshold.")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=["health", "quota"])
    args = parser.parse_args()
    check = check_health if args.check == "health" else check_quota
    raise SystemExit(0 if check() else 1)
