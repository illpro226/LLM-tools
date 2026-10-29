# ISS — repomap on a subdirectory ignores the repository's root .gitignore

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug (docs say "root `.gitignore`", which reads as the repo root)

## What broke

```
$ mkdir -p proj/sub/out && cd proj && git init -q .
$ printf 'out/\n' > .gitignore
$ printf 'def helper():\n    pass\n' > sub/h.py
$ printf 'def ignored():\n    pass\n' > sub/out/x.py
$ git status --short --ignored sub
?? sub/
!! sub/out/
$ repomap sub --max-tokens 0
repomap sub — 2 source files / 2 files  (ranking: heuristic, identifier references)

sub/
  out/
    x.py
  h.py
...
sub/out/x.py  [refs 0]
  sub/out/x.py:1 def ignored()
```

`repomap .` from `proj/` prunes `sub/out/`. `repomap sub` maps it in full.
Mapping a subtree (`repomap tools/x`) is the common call, so build output and
other ignored files in a subdirectory get mapped and ranked.

Expected: the `.gitignore` files from DIR up to the enclosing repo root are
applied, with each one's patterns relative to its own directory. At minimum, the
repo root's file. STATUS and ARCHITECTURE should say which "root" is meant.

## Why

`_load_gitignore(args.dir)` opens only `DIR/.gitignore`
(`tools/repomap/repomap.py:444`). Nested and parent files are out of scope
by design ("Negations and nested .gitignore files are not supported"). A
parent file is not a nested one, though, and the docs do not mention that
case.

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: every .gitignore from DIR up to the repo root applies, relative to its own directory (ancestor rules that would ignore DIR itself are dropped); pinned by test_subdir_applies_repo_root_gitignore, repomap v0.6.1.
