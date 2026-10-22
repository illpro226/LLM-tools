# xread --symbol and codediff do not read Rust

**RESOLVED 2026-10-21 (xread v0.7.0, repoindex v0.1.8, codediff v0.6.2)** Rust parsers added; symbols only.

Status: fixed
Fixed: 2026-10-21
Opened: 2026-10-12

## What broke

In TheAcid (a Rust crate), `xread --symbol` refuses every `.rs` file:

```
$ xread src/ans.rs --symbol Document
xread: unsupported file type for --symbol: src/ans.rs
```

`codediff` on a change that was mostly Rust analyzed only the Markdown:

```
8 of 13 files, 92% of changed lines not analyzed: src/dialog.rs, src/editor.rs, src/lib.rs, src/main.rs, src/sauce.rs, src/tui.rs, src/view.rs, tests/ans_codec.rs
```

The fallbacks were `sgrep "fn |struct |impl " FILE` to find line numbers, then a Read
with offset/limit. That works, but costs two calls per symbol instead of one. A 30 KB
`tui.rs` cannot be read whole (the Read hook refuses it), so `--symbol` is the tool the
hook points to, and it is the one that fails.

## Why

Confirmed: neither tool had a Rust parser (xread has none in `parser_for`; codediff takes symbols from `repoindex.extract`, which only knew Python, JS/TS and Go).

## What changed

xread v0.7.0 added `parse_rust` (`--symbol`, `--headings`, `--query` work on `.rs`). repoindex v0.1.8 added a symbols-only Rust extractor, so codediff v0.6.2 reports API/removed/behavior changes for Rust. Verified on a scratch repo: a signature change, a body change and a rename all appear, with no "not analyzed" line. Still not done: Rust refs/imports (call graph), and `repoindex build` still skips `.rs`.
