# ISS — codediff prints nothing for a moved function or a moved markdown section

Status: resolved
Severity: bug (markdown: also doc drift)
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

**Python:** swap the order of two top-level functions (`beta` moved above
`alpha`, both unchanged) and commit:

```
$ codediff --no-update HEAD~1..HEAD
codediff: HEAD vs HEAD~1 (1 file)

Risk flags: none
```

**Markdown:** move `## Install` below `## Usage`, both bodies unchanged:

```
$ codediff --no-update HEAD~1..HEAD
codediff: HEAD vs HEAD~1 (1 file)

Risk flags: none
```

Both diffs are real (+/- lines in git), but the output has no section at
all. It does not print `no changes`, and no `Mechanical` line or
`unanalyzed` share appears either. The reader cannot tell "one file
changed, and here is nothing about it" apart from a bug. For markdown,
STATUS.md says the structural pass reports "heading deltas, **body
movement**, and fenced-code changes" (ADR-009). A reordered section is
body movement, and it is not reported.

Expected: `Mechanical  beta moved (no content change)  lib.py:4` and
`Doc changes  ~ Install (section moved)  README.md:…`. At minimum, a
file that changed but produced no entry should get a line saying so.

## Why

Not verified in the source. Pairing by symbol name and by heading path
both find identical bodies on each side, so nothing is emitted. There is
no "moved" category, and no fallback line for a changed file that
produced no entries.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: symbols and markdown sections outside the longest in-order run report as `moved (no content change)` / `(section moved)`, and any changed file with no entry gets a fallback line; regression tests `test_moved_function_is_reported`, `test_moved_markdown_section_is_reported`, `test_changed_file_with_no_entry_still_gets_a_line`, codediff v0.6.7.
