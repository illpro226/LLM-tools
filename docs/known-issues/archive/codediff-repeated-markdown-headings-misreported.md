# codediff reports dozens of changed sections when a CHANGELOG entry is inserted

**RESOLVED 2026-10-21 (codediff v0.6.3)** Sections pair by heading path, then by content.

Status: fixed
Fixed: 2026-10-21
Opened: 2026-10-11

## What broke

In LLMAcademy, a new `## [1.3.0]` entry was inserted at the top of a
Keep-a-Changelog `CHANGELOG.md`. Nothing below it was touched:

```
$ git diff --numstat -- CHANGELOG.md
50	0	CHANGELOG.md
```

`codediff` reported the insertion as about forty changed sections, most with
large removals:

```
Doc changes
  + [1.3.0] - 2026-10-11 (new section, 2 lines)  CHANGELOG.md:14
  ~ Added (body -14 lines)                  CHANGELOG.md:19
  ~ Changed (body -18 lines)                CHANGELOG.md:45
  ~ Fixed (body +2 lines)                   CHANGELOG.md:51
  ...
  ~ Fixed (body -29 lines)                  CHANGELOG.md:97
  ...
```

Read at face value, that says history was rewritten, which is the risk a
reviewer runs codediff to rule out. It cost a second command (`git diff
--numstat`) to establish that the change was insert-only.

## Why

Most likely codediff pairs old and new markdown sections by heading text.
A changelog repeats `### Added`, `### Changed` and `### Fixed` under every
version, so inserting one version shifts every later pairing by one: each
`Added` is compared with the previous version's `Added`. This was not
confirmed in the codediff source.

## Seen again

2026-10-11, bible-atlas. A smaller trigger: one `### Added` subsection inserted
under an existing `## [Unreleased]`, with no new version heading. The diff was
`+7 -0`, and codediff reported `Added (body -56 lines)` and `Added (body +43
lines)` plus a phantom `Added (new section, 17 lines)` near the end of the file.
A single repeated heading is enough to shift the pairing, which supports the
guess above.

## Expected

Sections should be paired by their path through the heading tree
(`[1.2.2] > Fixed`, not `Fixed`), or by position when names repeat. A
pure insertion should report one new section and nothing else.

## What changed

codediff v0.6.3: section keys carry the heading path, and a title repeated under one parent is paired by content (identical, then most similar, then order). Confirmed cause: `_md_sections` keyed on `level/title/occurrence`. Tests insert a version entry and a second `### Added` under one parent; both failed on v0.6.2 and now report only the new sections.
