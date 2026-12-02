"""
Run an Apify task (or reuse its last successful run) and save the results.

  python scripts/fetch_apify.py --task POSTS_TASK_ID --out raw/posts.json
  python scripts/fetch_apify.py --task POSTS_TASK_ID --out raw/posts.json --last-run

Needs the APIFY_TOKEN environment variable. The task ID is shown on the task's
page in Apify Console (it also accepts "username~task-name").
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

API = os.environ.get("APIFY_API", "https://api.apify.com/v2")
WAIT_MINUTES = 45


def session():
    # Tidy up a pasted token: stray spaces or line breaks, quotes, or a "Bearer " prefix.
    token = (os.environ.get("APIFY_TOKEN") or "").strip().strip('"').strip("'").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token:
        sys.exit("APIFY_TOKEN isn't set. Add it under Settings > Secrets and variables > Actions.")
    if any(c.isspace() for c in token):
        sys.exit("APIFY_TOKEN has a space or line break in the middle. Copy it again from Apify Console "
                 "(Settings > API & Integrations) and paste it into the secret on its own.")
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {token}"
    return s


def check(r, what):
    if r.status_code == 401:
        sys.exit(f"{what}: Apify rejected the token (401). Check the APIFY_TOKEN secret.")
    if r.status_code == 404:
        sys.exit(f"{what}: not found (404). Check the task ID.")
    r.raise_for_status()
    return r.json()["data"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--last-run", action="store_true",
                    help="Use the task's last successful run instead of starting a new one")
    args = ap.parse_args()
    task = args.task.strip().strip('"').strip("'").strip().replace("/", "~")
    s = session()

    if args.last_run:
        run = check(s.get(f"{API}/actor-tasks/{task}/runs/last", params={"status": "SUCCEEDED"}), f"task {task}")
        print(f"apify: {task}: using last successful run from {run.get('finishedAt', '')[:16]}")
    else:
        run = check(s.post(f"{API}/actor-tasks/{task}/runs"), f"task {task}")
        print(f"apify: {task}: started run {run['id']}")
        deadline = time.time() + WAIT_MINUTES * 60
        while run["status"] in ("READY", "RUNNING"):
            if time.time() > deadline:
                sys.exit(f"apify: {task}: still running after {WAIT_MINUTES} minutes; giving up")
            run = check(s.get(f"{API}/actor-runs/{run['id']}", params={"waitForFinish": 60}), "run")
        if run["status"] != "SUCCEEDED":
            sys.exit(f"apify: {task}: run ended {run['status']}. Open the run in Apify Console to see why.")
        print(f"apify: {task}: finished")

    items, offset = [], 0
    while True:
        r = s.get(f"{API}/datasets/{run['defaultDatasetId']}/items",
                  params={"clean": "true", "format": "json", "offset": offset, "limit": 1000})
        r.raise_for_status()
        page = r.json()
        items += page
        if len(page) < 1000:
            break
        offset += 1000
    if not items:
        sys.exit(f"apify: {task}: the run returned no items. Check the task's input in Apify Console.")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(items), encoding="utf-8")
    print(f"apify: {task}: {len(items)} items saved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
