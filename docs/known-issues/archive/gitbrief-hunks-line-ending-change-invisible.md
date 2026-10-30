# ISS — gitbrief hunks shows a line-ending-only change as identical lines

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

Convert a committed LF file to CRLF (`core.autocrlf=false`):

```
$ printf 'héllo\nwörld\n' > u.txt && git add u.txt && git commit -qm x
$ printf 'héllo\r\nwörld\r\n' > u.txt
$ gitbrief hunks
u.txt (1 hunk, +2 -2)
  @@ -1,2 +1,2 @@
  -héllo
  -wörld
  +héllo
  +wörld
```

The `-` and `+` lines look identical. The `\r` is stripped when the diff is
split into lines, so an agent sees a rewrite with no visible content
change and cannot tell whether it is line endings, trailing whitespace or
an invisible character. Raw `git diff` at least keeps the `\r` bytes.

Expected: a marker such as `(line endings only: LF → CRLF)` on the file
header, or a visible `␍`/`\r` at the end of affected lines.

## Why

`_git` runs `subprocess.run(..., text=True, encoding="utf-8")`. Text
mode applies universal-newline translation, which turns every `\r\n` in
git's output into `\n` before gitbrief sees it. This affects every mode,
including `show FILE`. STATUS.md calls `show FILE` "byte-identical to
`git diff HEAD -- FILE`", which is false for any file with CRLF lines
(doc drift on top of the papercut). Passing `newline=""`, or decoding
bytes manually, would keep the `\r`.

Verified on Windows with `od -c`: `git diff HEAD -- u.txt` prints
`-héllo\n … +x\r\n +y\r\n`, so the change is visible in the bytes.
`gitbrief show u.txt` prints `\r\n` after **every** line, because the CR
is dropped on input and text-mode stdout adds one to each line on
output. LF lines and CRLF lines then come out byte-identical.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: diffs are read without newline translation; a line-ending-only change is labelled `line endings only: LF → CRLF` and its changed lines end in `␍` (a both-sides-CRLF edit carries no marks); STATUS no longer claims `show FILE` is byte-identical, gitbrief v0.5.0.
