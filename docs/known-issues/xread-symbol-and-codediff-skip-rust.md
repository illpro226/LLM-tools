# xread --symbol and codediff do not read Rust

Status: open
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

Unknown. Probably no Rust grammar or symbol table in either tool.

## What changed

Nothing yet.
