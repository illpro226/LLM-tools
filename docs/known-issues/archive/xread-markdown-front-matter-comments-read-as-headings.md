# ISS — xread markdown: `#` lines in front matter and HTML comments read as headings

Status: open
Severity: bug
Opened: 2026-10-29
Fixed: —

## What broke

A YAML front-matter comment (Jekyll/Hugo/Docusaurus files) and a `#` line
inside an HTML comment both appear in the outline as top-level headings.
Setext headings (`Title` over `=====`) do not appear at all.

```
$ printf -- '---\ntitle: x\n# not a heading\n---\n\nSetext Title\n============\n\n<!--\n# commented heading\n-->\n\n## Real\n' > fm.md
$ python tools/xread/xread.py fm.md --headings
fm.md:3  # not a heading
fm.md:10  # commented heading
fm.md:13  ## Real
$ python tools/xread/xread.py fm.md --symbol "Setext Title"
xread: symbol not found: Setext Title
```

Expected: `Setext Title` (level 1) and `## Real`. The front-matter line also
becomes the "top" heading level, so the real sections render one level
deeper, and `--symbol "not a heading"` returns a span ending inside the
front matter. Indented code (`    # x`) is already handled correctly.

## Why

`parse_markdown` tracks fences only. It has no front-matter, HTML-block or
setext rules.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: parse_markdown skips front matter and HTML comments and reads setext headings, xread v0.7.3
