# Plan #2565: the resource guard reads cgroup v1 memory limits

Paths are relative to `.sdlc/work/2565` (base `d1c06891`). Inputs: `.sdlc/research/2565.md`, `.sdlc/acceptance/2565.md`
(not edited). The code and tests below were run in a scratch copy of the base; the figures under "Measured" come from it.

## Scope

In: `linux_sample` takes `total` and `available` from a cgroup v1 memory limit, alone or next to v2; tests; one doc
line; the module docstring; a changelog entry.
Out, for the loop to report as follow-ups (see the last section): page cache in the v2 reader, the v1 CPU quota, the v2
mount root. `graph.py` is not edited: it already exits 3 once its budget is right (research M-3). No version file changes:
those are written by the release commit.

## Files

| File | Change |
| --- | --- |
| `skills/sigma-loop/scripts/resource_guard.py` | extract `_walk_up`; add `_cgroup_v1_chain`, `_count`, `_cgroup_v1_memory`, `_least`; two lines in `linux_sample`; docstrings |
| `tests/test_resource_guard.py` | v1 and hybrid fixtures, 11 tests; no existing line changes |
| `tests/test_graph.py` | 1 test; no existing line changes |
| `docs/knowledge-graph.md` | line 375: "(cgroup limits included)" becomes "(cgroup v1 and v2 limits included)" |
| `CHANGELOG.md` | one entry under `## Unreleased` |

`zones.py classify` answered `unknown` for each, so the surrounding code is followed. No new module.

## Decisions

- **D1. Both hierarchies are always read and the smaller figure is used.** A hybrid host has a v2 mount with no memory files,
  so "v1 only when there is no v2" would miss the limit. Room and limit are each minimised separately.
- **D2. Mount.** The v1 mount is the first with type `cgroup` whose super options hold `memory` as a whole item; the
  `/proc/self/cgroup` line is matched the same way. The mount's root (mountinfo field 4) is stripped from the path when it
  is a whole-component prefix, so a limit nested inside a container is found. Otherwise the path is joined as v2 does and
  the walk up still ends at the mount point, which covers a cgroup namespace.
- **D3. Limit** at a level is the smaller of `memory.limit_in_bytes` and `hierarchical_memory_limit`; the second also shows a
  limit set by an ancestor that is not visible. "Unlimited" needs no special case: `MemTotal` is smaller.
- **D4. Page cache.** Room is `limit - usage + total_inactive_file`. Counting that cache as used gave 0 available and a
  `critical` guard after one large file read (research M-4). Active cache still counts as used.
- **D5. Room is not raised by bad input.** A missing, valueless, non-numeric or negative cache figure counts as 0, so all usage
  is used. A negative result becomes 0. A cache figure above usage (the two files are read at different moments) is capped by the
  existing `available = min(available, total)`; no second clamp is added, because breaking one turned no test red.
- **D6. Unreadable usage with a readable limit** still caps `total` and `available` at the limit, as v2 does. Then
  `available` can be too high, by what is in use, but it is never above the limit.
- **D7. v2 is unchanged.** `_cgroup_chain` keeps its code; its last lines move to `_walk_up` verbatim. `_cgroup_room`,
  `_cgroup_limit` and `_cgroup_cpus` are not touched.
- **D8. Zero limit.** Room 0, and it is not used as `total` (v2's rule): with `total` 0, `derive` would not read as critical.

## Tasks

### Task 1: the reader (AC-1, AC-3)

1. In `tests/test_resource_guard.py`, before `test_linux_absent_psi_is_null`, add:

```python
MIB = 1024 * 1024
V1_UNLIMITED = 9223372036854771712          # what a 4 KiB-page kernel prints for "no limit"
V1_TOP = "sys/fs/cgroup/memory"


def v1_level(root, rel, limit=V1_UNLIMITED, used=0, stat=""):
    """One directory of the v1 memory hierarchy; `rel` is relative to the mount point."""
    for name, value in (("memory.limit_in_bytes", limit), ("memory.usage_in_bytes", used), ("memory.stat", stat)):
        _write(root, f"{V1_TOP}/{rel}/{name}", f"{value}\n")


def v1_fixture(root, *, path="/app", base="/", v2="0::/\n", **leaf):
    """A v1 tree as a hybrid host shows it: an empty v2 mount, decoys that are not the memory controller, and the
    memory hierarchy mounted from `base`. `leaf` is the level `app`; the mount point itself is unlimited."""
    fixture(root)
    _write(root, "proc/self/cgroup", "9:name=memory:/decoy\n5:cpu,cpuacct:/decoy\n"
                                     f"4:hugetlb,memory:{path}\n{v2}")
    _write(root, "proc/self/mountinfo",
           "29 25 0:25 / /sys/fs/cgroup/tmp rw - tmpfs memory rw,memory\n"
           "30 25 0:26 / /sys/fs/cgroup/unified rw - cgroup2 cgroup2 rw\n"
           "31 25 0:27 / /sys/fs/cgroup/named rw - cgroup cgroup rw,name=memory\n"
           "32 25 0:28 / /sys/fs/cgroup/cpu rw - cgroup cgroup rw,cpu,cpuacct\n"
           f"33 25 0:29 {base} /{V1_TOP} rw,relatime - cgroup cgroup rw,hugetlb,memory\n")
    v1_level(root, ".")
    v1_level(root, "app", **leaf)
    return pathlib.Path(root)


def reading(root):
    s = guard().linux_sample(root, cpus=2)
    return s.total // MIB, s.available // MIB


def test_v1_limit_is_the_total_and_the_room(tmp_path):
    """#2565. Controls: match `memory` as a substring of the controller field or of the mount options, or drop the
    filesystem type check, and a decoy is read instead."""
    assert reading(v1_fixture(tmp_path, limit=600 * MIB, used=100 * MIB)) == (600, 500)


@pytest.mark.parametrize("path, base, limited", [
    ("/docker/c1", "/docker/c1", "."),              # a container: its own cgroup is the mount point
    ("/docker/c1/inner", "/docker/c1", "inner"),    # a limit nested inside the container: needs the base stripped
    ("/docker/c10/x", "/docker/c1", "docker/c10/x"),  # a base that is only a string prefix is not stripped
    ("/", "/../../..", "."),                        # a cgroup namespace
    ("/a:b", "/", "a:b"),                           # a path that holds the separator
    ("/up/leaf", "/", "up"),                        # the limit is on an ancestor
], ids=["container", "nested", "string-prefix", "namespace", "colon", "ancestor"])
def test_v1_limit_is_found_wherever_it_is_mounted(tmp_path, path, base, limited):
    root = v1_fixture(tmp_path, path=path, base=base)
    v1_level(root, limited, limit=600 * MIB, used=100 * MIB)
    assert reading(root) == (600, 500)


def test_v1_limit_of_a_hidden_ancestor(tmp_path):
    root = v1_fixture(tmp_path, used=100 * MIB, stat=f"hierarchical_memory_limit {600 * MIB}")
    assert reading(root) == (600, 500)


@pytest.mark.parametrize("stat, room", [
    (f"inactive_file 1\ntotal_inactive_file {400 * MIB}", 500),   # used 500, of which 400 is reclaimable cache
    ("", 100),                                      # no figure: all of it counts as used
    ("total_inactive_file", 100), ("total_inactive_file x", 100), (f"total_inactive_file -{400 * MIB}", 100),
    (f"total_inactive_file {900 * MIB}", 600),      # more cache than usage: the room is the limit, never more
], ids=["cache", "missing", "no-value", "not-a-number", "negative", "over-usage"])
def test_v1_inactive_cache_is_room_but_never_overstated(tmp_path, stat, room):
    assert reading(v1_fixture(tmp_path, limit=600 * MIB, used=500 * MIB, stat=stat)) == (600, room)


def test_v1_usage_over_the_limit_is_no_room(tmp_path):
    assert reading(v1_fixture(tmp_path, limit=600 * MIB, used=601 * MIB)) == (600, 0)


@pytest.mark.parametrize("limit", [V1_UNLIMITED, "-1", "junk", ""], ids=["unlimited", "negative", "junk", "empty"])
def test_v1_without_a_limit_leaves_the_host_figures(tmp_path, limit):
    assert reading(v1_fixture(tmp_path, limit=limit, used=100 * MIB)) == (16384, 8192)


def test_v1_zero_limit_is_no_room_and_never_a_zero_total(tmp_path):
    assert reading(v1_fixture(tmp_path, limit=0, used=100 * MIB)) == (16384, 0)


def test_v1_unreadable_usage_still_caps_at_the_limit(tmp_path):
    root = v1_fixture(tmp_path, limit=600 * MIB)
    (root / V1_TOP / "app/memory.usage_in_bytes").unlink()
    assert reading(root) == (600, 600)


def hybrid(root, v1, v2):
    """Both hierarchies carry a limit; each argument is (limit, used) in MiB."""
    root = v1_fixture(root, v2="0::/app\n", limit=v1[0] * MIB, used=v1[1] * MIB)
    _write(root, "sys/fs/cgroup/unified/app/memory.max", f"{v2[0] * MIB}\n")
    _write(root, "sys/fs/cgroup/unified/app/memory.current", f"{v2[1] * MIB}\n")
    return root


def test_hybrid_takes_v1_when_it_is_smaller(tmp_path):
    assert reading(hybrid(tmp_path, v1=(600, 100), v2=(900, 100))) == (600, 500)


def test_hybrid_keeps_v2_when_it_is_smaller(tmp_path):
    assert reading(hybrid(tmp_path, v1=(900, 100), v2=(600, 100))) == (600, 500)


def test_hybrid_takes_each_figure_from_the_smaller(tmp_path):
    assert reading(hybrid(tmp_path, v1=(900, 800), v2=(600, 100))) == (600, 100)
```

2. Run `python3 -m pytest tests/test_resource_guard.py -q -p no:cacheprovider -k "v1 or hybrid"`. Expect every test to fail on its assertion,
   except the two marked `pin` under Tests (19 failed, 5 passed, counting parametrised cases).
3. In `resource_guard.py`, put this above `_cgroup_chain`, and replace the same lines at the end of `_cgroup_chain` (from
   `top = ` on) with `return _walk_up(root, mount, rel)`:

```python
def _walk_up(root, mount, rel):
    """Directories from cgroup `rel` up to and including the mount point, all under `root`."""
    top = os.path.normpath(os.path.join(root, mount.lstrip("/")))
    path = os.path.normpath(os.path.join(top, rel.strip().lstrip("/")))
    chain = []
    while True:
        chain.append(path)
        if path == top or len(path) <= len(top):
            return chain
        path = os.path.dirname(path)
```

4. Add after `_cgroup_limit`:

```python
def _cgroup_v1_chain(root):
    """`_cgroup_chain` for the cgroup v1 hierarchy that holds the memory controller."""
    cg, mi = _try(os.path.join(root, "proc/self/cgroup")), _try(os.path.join(root, "proc/self/mountinfo"))
    if cg is None or mi is None:
        return []
    entries = (line.split(":", 2) for line in cg.splitlines())                    # a path may itself hold ":"
    rel = next((e[2] for e in entries if len(e) == 3 and "memory" in e[1].split(",")), None)
    if rel is None:
        return []
    for line in mi.splitlines():
        left, _, right = line.partition(" - ")
        fields, fs = left.split(), right.split()
        if len(fields) >= 5 and fs[:1] == ["cgroup"] and "memory" in fs[-1].split(","):
            base, mount = fields[3], fields[4]
            if (rel + "/").startswith(base + "/"):    # the mount shows only this subtree (a container's view)
                rel = rel[len(base):]
            return _walk_up(root, mount, rel)
    return []


def _count(text):
    text = (text or "").strip()
    return int(text) if text.isdecimal() else None


def _cgroup_v1_memory(chain):
    """(room, limit) over a v1 chain; None where no level gives one. Inactive file cache is reclaimable, so it is not
    counted as used; when it cannot be read it is. `linux_sample` caps the room at the limit."""
    rooms, caps = [], []
    for directory in chain:
        stat = dict(line.split()[:2] for line in (_try(os.path.join(directory, "memory.stat")) or "").splitlines()
                    if len(line.split()) >= 2)
        limits = [n for n in (_count(_try(os.path.join(directory, "memory.limit_in_bytes"))),
                              _count(stat.get("hierarchical_memory_limit"))) if n is not None]
        used = _count(_try(os.path.join(directory, "memory.usage_in_bytes")))
        if limits:
            caps.append(min(limits))
            if used is not None:
                cache = _count(stat.get("total_inactive_file")) or 0
                rooms.append(max(min(limits) - used + cache, 0))
    return min(rooms, default=None), min((c for c in caps if c > 0), default=None)


def _least(*values):
    return min((v for v in values if v is not None), default=None)
```

5. In `linux_sample`:

```python
    chain = _cgroup_chain(root)
    v1_room, v1_limit = _cgroup_v1_memory(_cgroup_v1_chain(root))     # a hybrid host mounts both; the smaller binds
    room = _least(_cgroup_room(chain), v1_room)
    ...
    limit = _least(_cgroup_limit(chain), v1_limit)
```

6. Docstrings. The module contract's Linux bullet says "cgroup v1 and v2", gives both formulas (`memory.max - memory.current`
   for v2, `limit - (usage - total_inactive_file)` for v1) and says `cpu.max` is v2 only. `linux_sample` says "cgroup (v1 or v2) tree".
7. Run the goal's verification command. Expect 0 failures.
8. Run the controls below, one at a time, restoring the file after each.

### Task 2: the build stops at that budget (AC-2)

1. In `tests/test_graph.py`, before `test_unsupported_host_refuses`, add:

```python
@posix_only
def test_a_cgroup_v1_limit_is_the_build_budget(tmp_path, capsys):
    """#2565: the real reader, not an injected figure. A 20 MiB limit gives a 10 MiB budget, which big.py does not fit;
    without the v1 reader the budget is 4 GiB and this build exits 0."""
    root = repo(tmp_path, {"big.py": "x = 1\n" * 40000, "c.py": "import d\n", "d.py": "def d():\n    pass\n"},
                ignore=None)
    limit, host, out = 20 << 20, tmp_path / "host", tmp_path / "f.json"
    write(host, {"proc/meminfo": "MemTotal: 16777216 kB\nMemAvailable: 8388608 kB\n",
                 "proc/self/cgroup": "4:memory:/app\n",
                 "proc/self/mountinfo": "33 25 0:29 / /sys/fs/cgroup/memory rw - cgroup cgroup rw,memory\n",
                 "sys/fs/cgroup/memory/app/memory.limit_in_bytes": "%d\n" % limit,
                 "sys/fs/cgroup/memory/app/memory.usage_in_bytes": "0\n"})
    guard = G._load("resource_guard")
    run = inproc(capsys, root, out=str(out), peak=lambda: 0, sample=lambda: guard.linux_sample(str(host)))
    assert run.code == 3 and "covered 2 of 3" in run.out and "budget: 10 MiB" in run.out, run.out
    assert not out.exists()
```

2. See it red with Task 1's reader change undone (the build exits 0), then green with it.
3. Real check, not a repository test, because it needs root and a writable v1 mount: repeat research M-2 with this tree. Make a
   new child v1 cgroup, set 600 MiB on that child only, and run `graph.py build` on the generated 20,000-file repository. Expect
   exit 3 and a `covered N of M` line where the base gave exit 137 and no output. Remove the child cgroup afterwards; change no
   existing limit. If it cannot be run, say so in the pull request.

### Task 3: words

1. Change `docs/knowledge-graph.md:375` as in the table.
2. Under `## Unreleased` in `CHANGELOG.md`:

```markdown
- **The resource guard reads cgroup v1 memory limits (#2565)**: in a container whose memory controller is cgroup v1, `total` and `available` now come from that limit, as they already did on v2, so a local graph build that does not fit exits 3 and says what it covered instead of being killed with no output. Before you upgrade: on such a host the loop's memory reserve, holds and verify worker count follow the limit too, so it can admit less work than before. Inactive file cache is not counted as used. The v1 CPU quota is still not read.
```

   Keep the "instead of being killed" claim only if Task 2 step 3 was run; otherwise say it was tested on fixtures only.

## Red controls

Break each clause alone and see the named test fail. All 25 were tried in the scratch copy and each went red. `R` = `tests/test_resource_guard.py`.

| Clause | Break | Goes red in `R` |
| --- | --- | --- |
| v1 line: whole item | `"memory" in e[1]` | `test_v1_limit_is_the_total_and_the_room` |
| v1 line: split at most twice | `split(":")[:3]` | `test_v1_limit_is_found_wherever_it_is_mounted[colon]` |
| mount: controller option | drop the `"memory" in ...` half | `test_v1_limit_is_the_total_and_the_room` |
| mount: whole option | `"memory" in fs[-1]` | same |
| mount: filesystem type | drop the `fs[:1]` half | same |
| root strip | `pass` for the strip | `...wherever_it_is_mounted[nested]` |
| root strip: component boundary | `rel.startswith(base)` | `...wherever_it_is_mounted[string-prefix]` |
| root strip: only when a prefix | `if True` | `...wherever_it_is_mounted[string-prefix]` |
| limit: own file | `None` for it | `test_v1_limit_is_the_total_and_the_room` |
| limit: hierarchical | `None` for it | `test_v1_limit_of_a_hidden_ancestor` |
| limit: ancestors | walk `chain[:1]` | `...wherever_it_is_mounted[ancestor]` |
| limit: zero | drop `if c > 0` | `test_v1_zero_limit_is_no_room_and_never_a_zero_total` |
| usage | treat as 0 | `test_v1_limit_is_the_total_and_the_room` |
| usage: unreadable | also skip the limit | `test_v1_unreadable_usage_still_caps_at_the_limit` |
| usage: above the limit | drop `max(..., 0)` | `test_v1_usage_over_the_limit_is_no_room` |
| cache term | drop `+ cache` | `test_v1_inactive_cache_is_room_but_never_overstated[cache]` |
| cache above usage | drop `available = min(available, total)` | `...never_overstated[over-usage]` |
| numbers: digits only | accept a leading `-` | `...never_overstated[negative]` |
| `memory.stat`: short lines | drop the length test | `...never_overstated[no-value]` |
| min: v1 room | use the v2 room only | `test_v1_limit_is_the_total_and_the_room` |
| min: v1 limit | use the v2 limit only | same |
| min: v2 room | use the v1 room only | `test_hybrid_keeps_v2_when_it_is_smaller` |
| min: v2 limit | use the v1 limit only | same |
| min: hybrid host | read v1 only when the v2 chain is empty | `test_v1_limit_is_the_total_and_the_room` |
| min | `max` in `_least` | the three `test_hybrid_*` |

## Tests

- `tests/test_resource_guard.py::test_v1_limit_is_the_total_and_the_room`
- `tests/test_resource_guard.py::test_v1_limit_is_found_wherever_it_is_mounted`
- `tests/test_resource_guard.py::test_v1_limit_of_a_hidden_ancestor`
- `tests/test_resource_guard.py::test_v1_inactive_cache_is_room_but_never_overstated`
- `tests/test_resource_guard.py::test_v1_usage_over_the_limit_is_no_room`
- `tests/test_resource_guard.py::test_v1_zero_limit_is_no_room_and_never_a_zero_total`
- `tests/test_resource_guard.py::test_v1_unreadable_usage_still_caps_at_the_limit`
- `tests/test_resource_guard.py::test_hybrid_takes_v1_when_it_is_smaller`
- `tests/test_resource_guard.py::test_hybrid_takes_each_figure_from_the_smaller`
- `tests/test_graph.py::test_a_cgroup_v1_limit_is_the_build_budget`
- `tests/test_resource_guard.py::test_v1_without_a_limit_leaves_the_host_figures` pin: a v1 host with no limit must keep today's figures
- `tests/test_resource_guard.py::test_hybrid_keeps_v2_when_it_is_smaller` pin: a v2 limit must keep today's figures

## Reuse

- RU-1: `_walk_up` is extracted from `_cgroup_chain` and used by both chains (Task 1, step 3).
- RU-2: the minimum over the chain is written again for v1 in `_cgroup_v1_memory`; the file names, number rules and cache term differ, and the v2 functions stay untouched (D7).
- RU-3: `v1_fixture` calls the existing `fixture` for everything but the cgroup files (Task 1, step 1).
- RU-4: `graph.build` and its exit 3 are used as they are (Task 2).

## Test map

- AC-1: tests/test_resource_guard.py::test_v1_limit_is_the_total_and_the_room, tests/test_resource_guard.py::test_v1_limit_is_found_wherever_it_is_mounted, tests/test_resource_guard.py::test_v1_limit_of_a_hidden_ancestor, tests/test_resource_guard.py::test_hybrid_takes_v1_when_it_is_smaller
- AC-2: tests/test_graph.py::test_a_cgroup_v1_limit_is_the_build_budget
- AC-3: tests/test_resource_guard.py::test_v1_limit_is_the_total_and_the_room, tests/test_graph.py::test_a_cgroup_v1_limit_is_the_build_budget
- AC-4: UNTESTABLE: no new test can show it; the verification command and an unchanged diff of the existing tests do

## Definition of done

- `python3 -m pytest tests/test_resource_guard.py tests/test_resource_guard_limits.py -q -p no:cacheprovider`: 0 failed (scratch copy: 116 passed, 5 skipped; the base had 92 and 5).
- `python3 -m pytest tests/test_graph.py -q -p no:cacheprovider`: 0 failed. The goal's verification command does not run this file, so AC-2 needs this one.
- `python3 -m pytest tests/test_resource*.py tests/test_changelog_release_layout.py tests/test_docs.py -q -p no:cacheprovider`: 0 failed. This covers the callers in research BR-11 to BR-13.
- `git diff d1c06891 -- tests` has no removed line.
- The red controls and the outcome of Task 2 step 3 are recorded for the review.

## Measured

Linux container, hybrid cgroup layout, Python 3 with pytest 9.1.1, in a scratch copy.

- Without the reader change: 20 failed, 5 passed (parametrised cases); the 5 are the pins.
- With it: the three commands above pass.
- On this host, which has a real v1 limit, the base reports `total` 16868503552 and the changed reader 14338224128.
- `tests/test_doc_claims.py` has 2 failures on the unmodified base (`test_acceptance_docs_name_extend_and_check_gestures`,
  `test_acceptance_changelog_unreleased_entry`) and the same 2 with this change. Not caused by it and not fixed here.
- Not measured: the real 600 MiB build with this code (Task 2 step 3), a real Docker or Kubernetes v1 host, the full suite.

## Risks and limits

- On v1 hosts the loop will admit less work than before, because it now sees the real limit. That is the aim, and the changelog says so.
- With `memory.use_hierarchy=0` (older kernels) an ancestor's limit does not bind, so the figure can be too low, never too high.
- Room under a limit set by a hidden ancestor can be too high: its other users are not visible. It is still at most that limit.
- Mountinfo escapes such as `\040` are not decoded, as in the v2 reader. A mount root with an escaped character is then not
  stripped: the mount point's own limit is still found, a limit nested below it is not.
- Cost: one more read of two small `/proc` files and three small files per cgroup level, for each sample.

## Follow-ups to report (not in this change)

1. The v2 reader counts page cache as used (`memory.current`), so a v2 container with a full cache should also read 0 available. Read from the code, not measured.
2. The v1 CPU quota (`cpu.cfs_quota_us`) is not read, so `cpu_count` is too high in such a container.
3. The v2 chain ignores the mount root, so a limit nested inside a container can be missed.
4. The two `tests/test_doc_claims.py` failures on the base. The tests read the 13 newest changelog sections, and the entry they look for appears to have moved past that window.
