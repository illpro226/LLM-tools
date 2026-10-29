# ISS — repomap --focus with an absolute path, or different case, passes the check and then matches nothing

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug

## What broke

Fixture `proj/` holds `src/app.py` and `sub/h.py`, each with one function.

```
$ cd proj
$ repomap . --focus "$(pwd -W)/src" --max-tokens 0 | tail -3
sub/h.py  [refs 0]  (1 symbol)

(2 files outside --focus C:/Users/.../proj/src collapsed to one line; drop --focus for their outlines)
$ echo $?
0

$ repomap . --focus SRC --max-tokens 0 | tail -1          # Windows
(2 files outside --focus SRC collapsed to one line; drop --focus for their outlines)
```

In both runs `src/app.py`, the focused file, is collapsed along with
everything else. The result is a map with no outlines at all, and it exits 0.
The archived `repomap-focus-with-dot-slash-prefix-matches-nothing.md` fixed
the `./` form of this bug. These two forms get through.

Expected: the focus is resolved against DIR (absolute paths made relative,
and an error if they point outside DIR), and matching uses the real on-disk
case. Failing that, an error when the focus matches no scanned file or
directory.

## Why

`main` checks `os.path.exists(os.path.join(args.dir, focus))`
(`tools/repomap/repomap.py:832`). `join` with an absolute second argument
returns that argument, and Windows' filesystem ignores case, so both checks
pass. `_in_focus` and `_related` then compare the raw string, case-sensitive,
against repo-relative paths, and nothing matches.

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: --focus is resolved against DIR (absolute made relative, outside DIR exits 2, on-disk case used); pinned by test_focus_absolute_or_other_case_resolves_against_dir, repomap v0.6.2.
