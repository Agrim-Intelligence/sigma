"""Test helper (#2467): a CLI run through a fake `gh` must not depend on the wall-clock refill of the
per-account GraphQL bucket (`gh_quota`: BURST points, one back every REFILL_SECONDS).

`gh_quota` keeps that bucket in the resource folder. A test that runs many CLI calls shares it with
every earlier test in the worker unless it has a folder of its own, and on a fast machine the loop
outruns the refill and a call is refused. `own_resource_dir` gives the test its own folder; `refill`
puts the bucket back to BURST through `gh_quota`'s own state writer, so the format is never copied here.
"""
import importlib.util
import os
import pathlib
import time

_SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"


def _gh_quota():
    spec = importlib.util.spec_from_file_location("gh_quota_for_tests", _SCRIPTS / "gh_quota.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def own_resource_dir(env, folder):
    """Point `env` (a dict a test passes to its subprocesses) at its own resource folder."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    env["SIGMA_RESOURCE_DIR"] = str(folder)
    return env


def refill(env, tokens=None, updated=None):
    """Put the account's bucket back to BURST points (or `tokens`, stamped `updated`) as of now.

    Raises when the write did not happen (`gh_quota._update` fails open and returns None), because a
    silently unwritten reset would leave the test timing-dependent again."""
    quota = _gh_quota()
    spend = quota.BURST if tokens is None else tokens
    stamp = time.time() if updated is None else updated

    def put(entry):
        entry["tokens"] = float(spend)
        entry["updated"] = stamp
        entry["hold_until"] = 0
        return True

    if quota._update(quota.account_key(env), put, env) is not True:
        raise RuntimeError("gh bucket under %s was not written" % quota.bucket_path(env))
    return quota.bucket_path(env)
