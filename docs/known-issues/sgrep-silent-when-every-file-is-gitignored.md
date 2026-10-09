# sgrep prints nothing when every file under PATH is gitignored

Status: open
Opened: 2026-10-09

## What broke

Searching Claude Code's transcripts, where 126 of 152 files contain the string:

```
$ cd ~/.claude/projects && sgrep prompt_snapshot . --counts-only; echo "exit=$?"
exit=1
```

There is no output at all: no "0 matches", and nothing saying files were
skipped. The result reads as "nothing matched". `--help` has no flag to search
ignored files. The guard hook denies raw `rg`/`grep`, so the agent wrote a
Python one-off instead.

## Why

`~` is a git repository, and its `.gitignore` has `/.claude/projects/*/*`
(`git check-ignore -v` confirms). sgrep runs `rg` with its default ignore
handling, so every file is skipped before matching starts.

## What changed

Nothing yet. Candidates: when rg searched zero files, say so on stderr
("0 files searched — all ignored? try --no-ignore"); and add `--no-ignore`,
which passes through to `rg --no-ignore`.
