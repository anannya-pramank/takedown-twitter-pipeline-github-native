"""
One-off backfill: runs the `backfill_queries` in config/keywords.yaml over past
date windows and writes the results in the same shape as fetch_tweets.py, so the
same review steps can read them.

Slow on purpose: one search every ~18 s, and a long pause after repeated failures.
If searches still fail after that pause it stops and keeps what it has.

Env vars: TWITTER_AUTH_TOKEN, TWITTER_CT0, PROXY_URL (optional), CONFIG_PATH,
          RAW_OUTPUT_PATH, SINCE, UNTIL (YYYY-MM-DD), STEP_DAYS, MAX_MINUTES
"""
import json
import os
import time
from datetime import date, timedelta

import yaml

from fetch_tweets import build_child_env, normalize, run_twitter_cli


def windows(since, until, step):
    while since < until:
        end = min(since + timedelta(days=step), until)
        yield since, end
        since = end


def main():
    env = build_child_env()
    with open(os.environ.get("CONFIG_PATH", "config/keywords.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    since, until = date.fromisoformat(os.environ["SINCE"]), date.fromisoformat(os.environ["UNTIL"])
    step, minutes = int(os.environ.get("STEP_DAYS") or 14), float(os.environ.get("MAX_MINUTES") or 300)
    n, pause = str(cfg.get("results_per_backfill_query", 40)), float(os.environ.get("PAUSE_SECONDS") or 18)
    out_path = os.environ["RAW_OUTPUT_PATH"]
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)

    seen, items, fails, paused, began, done = set(), [], 0, False, time.time(), 0
    # newest window first, so a run that stops early has covered the most useful dates
    jobs = [(a, b, q) for a, b in reversed(list(windows(since, until, step))) for q in cfg["backfill_queries"]]
    stopped = ""
    for a, b, q in jobs:
        if time.time() - began > minutes * 60:
            stopped = f"time limit, at window {a}..{b}"
            break
        data = run_twitter_cli(["search", q, "--since", str(a), "--until", str(b), "-n", n], env, timeout=120)
        if data is None:
            fails += 1
            if fails >= 4:
                if paused:
                    stopped = f"searches keep failing, at window {a}..{b}"
                    break
                print("[warn] four failures in a row; pausing 15 minutes")
                time.sleep(15 * 60 if pause else 0)
                paused, fails = True, 0
        else:
            fails, done = 0, done + 1
            fresh = [t for t in data if t.get("id") not in seen]
            seen.update(t.get("id") for t in fresh)
            items.extend(normalize(fresh, "backfill", q))
        time.sleep(pause)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False)
    line = f"{done}/{len(jobs)} searches answered, {len(items)} different tweets" + (f"; stopped early: {stopped}" if stopped else "")
    print("[info]", line)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(f"### Backfill {since} to {until}\n\n{line}\n")
    if not done:
        raise SystemExit("no search returned data; check cookie validity")


if __name__ == "__main__":
    main()