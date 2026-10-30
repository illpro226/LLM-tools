# ISS — repoindex STATUS.md says both that multi-line template literals are and are not handled

Status: open
Opened: 2026-10-29
Fixed: —
Severity: doc drift

## What broke

`tools/repoindex/STATUS.md` says, in the implemented list: "The JS/TS
scanner carries a multi-line template literal across lines". Under "Not
done / later" it says: "JS/TS template literals spanning multiple lines
aren't state-tracked (their inner braces can skew depth, same limitation
as xread/repomap)".

The first is true:

```
# m.js: function a() { const s = `line {\n  more } {{ text\n`; return s; }  then  function b() at line 8
repoindex build && repoindex sql "select qualname,line_start from symbols"
m.js::a   1
m.js::b   8
```

Expected: drop the stale "Not done" sentence. The fix was the archived
`repoindex-js-scanner-loses-symbols-after-multiline-template-literal`.

## Why

The fix updated the implemented list but not the limitations list.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: dropped the stale "Not done" sentence from STATUS.md (behaviour already covered by test_symbols_after_a_multiline_template_literal_are_found), repoindex v0.1.11 (docs only)
