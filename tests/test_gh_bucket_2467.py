"""#2467: the test helper that keeps CLI loops off the GraphQL bucket's refill clock."""
import time

import gh_bucket


def _quota():
    return gh_bucket._gh_quota()


def test_refill_puts_a_drained_bucket_back_to_burst(tmp_path):
    env = gh_bucket.own_resource_dir({}, tmp_path / "res")
    quota = _quota()
    gh_bucket.refill(env, tokens=0, updated=time.time() + 1e7)      # empty, and no refill coming
    assert quota.acquire(env=env)[0] is False
    gh_bucket.refill(env)
    assert all(quota.acquire(env=env)[0] for _ in range(quota.BURST))
    assert quota.acquire(env=env)[0] is False                        # BURST points, no more


def test_own_resource_dir_isolates_two_tests(tmp_path):
    a = gh_bucket.own_resource_dir({}, tmp_path / "a")
    b = gh_bucket.own_resource_dir({}, tmp_path / "b")
    quota = _quota()
    gh_bucket.refill(a, tokens=0, updated=time.time() + 1e7)
    assert quota.acquire(env=a)[0] is False
    assert quota.acquire(env=b)[0] is True                           # b's bucket is untouched
