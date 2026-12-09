"""Record the sleeps ONE module asks for, not every thread's (#2391).

`monkeypatch.setattr(module.time, "sleep", ...)` replaces `time.sleep` for the whole process, so a test that
asserts `slept == []` also counts every other thread's sleep. In a loaded container that was thousands of 1 ms
sleeps and the test read them as retries. Here `module.time` becomes a copy of `time` whose `sleep` records.
"""
import time
import types


def own_sleeps(monkeypatch, module, slept):
    clock = types.SimpleNamespace(**{n: getattr(time, n) for n in dir(time) if not n.startswith("__")})
    clock.sleep = lambda seconds: slept.append(seconds)
    monkeypatch.setattr(module, "time", clock)
