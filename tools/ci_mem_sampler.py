#!/usr/bin/env python3
"""Run a command and report the peak memory of its whole process tree (#2430).

    python3 tools/ci_mem_sampler.py [--interval SECONDS] -- <command> [args ...]

The command runs as a child; a sampler thread reads `ps -axo pid=,ppid=,rss=` every interval (default 5 s;
works on Linux and macOS) and sums the RSS (KiB) of the child and every descendant, and reads the machine's
available memory. After the command ends, whatever its exit status, one `ci_mem_sampler:` summary is printed
to stderr and the command's exit status is returned. The summary is also printed when this process is
terminated (SIGTERM/SIGINT): the child is terminated first, so a step cancelled by the runner still reports.

It measures; it never limits, pauses or kills a process (no SIGSTOP), and spawns nothing in the background
that outlives the command. Not measured by design: PSS (tree RSS double-counts pages shared by fork), and
peaks that fall between two samples (the interval is the resolution). Available memory is `MemAvailable`
on Linux and (free + inactive + speculative) pages from `vm_stat` on macOS; where neither is readable the
summary says `unavailable` instead of a number.
"""
import os
import re
import signal
import subprocess
import sys
import threading
import time


def process_table():
    """{pid: (ppid, rss_kib)} for every process, or {} when `ps` cannot be read."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,rss="], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    table = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            table[int(parts[0])] = (int(parts[1]), int(parts[2]))
    return table


def tree_rss(table, root):
    """(total RSS KiB, process count) of `root` and all its descendants in `table`."""
    kids = {}
    for pid, (ppid, _) in table.items():
        kids.setdefault(ppid, []).append(pid)
    seen, todo, total = set(), [root], 0
    while todo:
        pid = todo.pop()
        if pid in seen or pid not in table:
            continue
        seen.add(pid)
        total += table[pid][1]
        todo.extend(kids.get(pid, ()))
    return total, len(seen)


def free_mb():
    """Available memory in MB, or None when it cannot be read here."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    try:
        out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=20).stdout
        size = int(re.search(r"page size of (\d+) bytes", out).group(1))
        pages = sum(int(re.search(r"Pages %s:\s+(\d+)" % k, out).group(1)) for k in ("free", "inactive", "speculative"))
        return pages * size // (1024 * 1024)
    except (OSError, subprocess.SubprocessError, AttributeError, ValueError):
        return None


class Sampler:
    def __init__(self, root, interval, table_fn=process_table, free_fn=free_mb):
        self.root, self.interval, self.table_fn, self.free_fn = root, interval, table_fn, free_fn
        self.peak_kib = self.peak_procs = self.samples = 0
        self.min_free = None
        self.stop = threading.Event()

    def sample(self):
        total, procs = tree_rss(self.table_fn(), self.root)
        self.samples += 1
        self.peak_kib = max(self.peak_kib, total)
        self.peak_procs = max(self.peak_procs, procs)
        free = self.free_fn()
        if free is not None:
            self.min_free = free if self.min_free is None else min(self.min_free, free)

    def run(self):
        while not self.stop.is_set():
            self.sample()
            self.stop.wait(self.interval)

    def summary(self, status):
        free = "unavailable" if self.min_free is None else "%d MB" % self.min_free
        return ("ci_mem_sampler: peak tree RSS %d MB (%d processes at most), lowest available memory %s, "
                "%d samples every %gs, exit status %s. Resolution is the interval; PSS not measured."
                % (self.peak_kib // 1024, self.peak_procs, free, self.samples, self.interval, status))


def main(argv):
    interval = 5.0
    args = list(argv)
    if args[:1] == ["--interval"] and len(args) > 2:
        interval = float(args[1])
        args = args[2:]
    if args[:1] != ["--"] or len(args) < 2:
        sys.stderr.write(__doc__)
        return 2
    try:
        child = subprocess.Popen(args[1:])
    except OSError as e:
        sys.stderr.write("ci_mem_sampler: cannot start %s: %s\n" % (args[1], e))
        return 127
    sampler = Sampler(child.pid, interval)
    thread = threading.Thread(target=sampler.run, daemon=True)
    thread.start()

    def forward(signum, _frame):
        child.terminate()                    # the wait below returns and the summary prints

    signal.signal(signal.SIGTERM, forward)
    signal.signal(signal.SIGINT, forward)
    status = child.wait()
    sampler.stop.set()
    thread.join(timeout=30)
    sampler.sample()                          # one last read, after the tree has exited
    sys.stderr.write(sampler.summary(status) + "\n")
    sys.stderr.flush()
    return status if status >= 0 else 128 - status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
