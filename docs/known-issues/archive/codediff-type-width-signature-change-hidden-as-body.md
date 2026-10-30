# ISS — codediff hides a signature change when only digits inside identifiers differ (`u32`→`u64`, `int32`→`int64`)

Status: resolved
Severity: bug
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
// lib.rs, committed
pub fn area(w: u32, h: u32) -> u32 {
    w * h
}
```

```
$ # change to: pub fn area(w: u64, h: u64) -> u64 { … } and commit
$ codediff --no-update HEAD~1..HEAD
codediff: HEAD vs HEAD~1 (1 file)

Behavior changes
  ~ area()  body changed  lib.rs:1

Risk flags: none
```

A changed parameter and return type on a `pub fn` is an API change.
codediff reports it as a body change, with no `API changes` entry and no
`public API surface touched` flag. The same happens in every language
when the only difference is digits inside an identifier. Checked directly
against the masking function:

```
$ python -c "import codediff as c; print(c._mask_literals('func F(a int32) int32') == c._mask_literals('func F(a int64) int64'))"
True
```

All of these signature pairs compare equal after masking:
`u32`/`u64` (Rust), `int32`/`int64` (Go), `Uint8Array`/`Uint16Array`
(TS), `Vec2`/`Vec3` (Python).

Expected: `API changes  ~ pub fn area(w: u32, h: u32) -> u32 → pub fn area(w: u64, h: u64) -> u64`
plus the risk flag, as for any other signature edit.

## Why

`_LIT_RE = re.compile(r"\d+\.\d+|\d+|'…'|\"…\"")` (codediff.py:78) has no
word boundary, so the `32` in `u32` is masked as a numeric literal. In the
common-symbol loop, `_mask_literals(sig_b) == _mask_literals(sig_a)`, so
the change is treated as a literal/default-value edit. `_literal_pairs`
then finds no literal-token pairs (`u32` vs `u64` are identifier tokens),
so `sig_changed` stays False and the edit falls through to
`body changed`. A `\b` / `(?<![\w.])` guard on the numeric alternatives
would fix it.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: numbers are masked only as whole tokens (`(?<!\w)…(?!\w)` guard on `_LIT_RE`), so `u32` → `u64` is reported under API changes with the public-API flag; regression test `test_type_width_change_is_a_signature_change`, codediff v0.6.4.
