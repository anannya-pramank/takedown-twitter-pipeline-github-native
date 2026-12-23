"""Run: python fetch/test_fetch.py"""
import json
import subprocess
from types import SimpleNamespace

import fetch_tweets as f

ok, bad = (lambda: [{"id": "1"}]), (lambda: None)
items, success = f.collect([("query", "a", ok)] + [("query", "b", bad)] * 9, pause=0, max_fails=3)
assert success and len(items) == 1 and items[0]["_source_value"] == "a"

calls = []
f.collect([("query", "x", lambda: calls.append(1))] * 9, pause=0, max_fails=3)
assert len(calls) == 3, "stops when throttled"
calls.clear()
f.collect([("query", "x", lambda: calls.append(1) or [])] * 9, pause=0, max_fails=3)
assert len(calls) == 9, "no results is not a failure"

err = json.dumps({"ok": False, "error": {"code": "rate_limited", "message": "slow down"}})
subprocess.run = lambda *a, **k: SimpleNamespace(returncode=1, stdout=err, stderr="")
assert f.run_twitter_cli(["search"], {}) is None
print("ok")
