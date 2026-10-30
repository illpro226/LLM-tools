# ISS — structo `--path` cannot reach a key that contains `.` or `[`

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
$ printf '{"a":{"b.c":1}}' > p.json
$ python tools/structo/structo.py p.json            # schema shows the key
root: object
  a: object  100%
    b.c: int  100%  e.g. 1
$ python tools/structo/structo.py p.json --path a.b.c
structo: --path not found in p.json
$ python tools/structo/structo.py p.json --path 'a[b.c]'
structo: bad --path 'a[b.c]' (expected like a.b[0].c)
```

Dotted keys are common: k8s labels (`app.kubernetes.io/name`), VS Code
`settings.json`, package `exports` maps (`"./sub"`). The schema shows a key
the caller then cannot zoom into or `--select`. Expected: a quoting form,
such as `a["b.c"]` (jq-style) or `a.'b.c'`.

## Why

The `--path` grammar splits on `.` and `[N]` with no escape.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: `a["b.c"]` (JSON escapes) or `a['b.c']` quotes a key in `--path` and `--select`, structo v0.9.0
