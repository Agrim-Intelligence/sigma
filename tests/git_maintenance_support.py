"""One place that switches git background maintenance off for every fixture repository (#1765).

A fixture's own `git commit` can start `git maintenance run --auto` / `git gc --auto` in the background; its
`.git/objects/maintenance.lock` then appears between two tree snapshots and the test flakes under xdist. Rather than
patching each fixture, `conftest.py` calls `disable_maintenance(os.environ)` at import, so every git a test process (or
any child that inherits the environment) runs sees `maintenance.auto=false` and `gc.auto=0`, whichever repository it
creates. The mechanism is git's `GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_n`/`GIT_CONFIG_VALUE_n` (git >= 2.31), which outranks
repository config and is not touched by `GIT_CONFIG_GLOBAL`. Entries already present are kept; ours are appended.
Not covered: a child launched with an explicit `env=` that omits these variables, and a test that deletes them itself.
"""
SETTINGS = (("maintenance.auto", "false"), ("gc.auto", "0"))


def disable_maintenance(environ):
    """Append SETTINGS to `environ`'s GIT_CONFIG_COUNT block, idempotently. Returns `environ`."""
    try:
        count = int(environ.get("GIT_CONFIG_COUNT") or 0)
    except ValueError:
        count = 0
    have = {environ.get("GIT_CONFIG_KEY_%d" % i): environ.get("GIT_CONFIG_VALUE_%d" % i) for i in range(count)}
    for key, value in SETTINGS:
        if have.get(key) == value:
            continue
        environ["GIT_CONFIG_KEY_%d" % count] = key
        environ["GIT_CONFIG_VALUE_%d" % count] = value
        count += 1
    environ["GIT_CONFIG_COUNT"] = str(count)
    return environ
