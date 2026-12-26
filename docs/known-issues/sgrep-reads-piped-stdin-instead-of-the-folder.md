# sgrep with no PATH reports "no matches" when stdin is a pipe

Found 2026-12-26 while running the suite inside Ember over SSH.

**What breaks.** `sgrep PATTERN` without a PATH searches the current folder only
when stdin is a terminal, closed or `/dev/null`. When stdin is a pipe it exits 1
with no output, which reads as "no matches".

```
$ printf 'def add(a, b):\n    return a + b\n' > calc.py
$ sgrep add < /dev/null     # finds calc.py:1, exit 0
$ echo | sgrep add          # prints nothing, exit 1
$ echo | sgrep add .        # finds calc.py:1, exit 0
```

**When it happens.** Whenever the caller leaves a pipe on stdin: commands run
over `ssh host 'sgrep ...'`, and most agent harnesses and CI runners.

**Why.** `tools/sgrep/sgrep.py:226` starts ripgrep with `subprocess.Popen` and no
`stdin=`, so ripgrep inherits the pipe. Given no path and a readable stdin,
ripgrep searches stdin instead of the folder.

**Expected.** The same result as `sgrep PATTERN .`. A silent false "no matches"
is the worst way for a search tool to fail, because the agent believes it.

**Likely fix.** Pass `stdin=subprocess.DEVNULL`, unless searching piped text is
meant to be supported; then pass `.` when no PATH is given. Check the other
tools that start ripgrep or git for the same pattern.

**Workaround.** Always give a PATH.
