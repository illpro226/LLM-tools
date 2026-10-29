# ISS — structo: YAML aliases are reported as type `alias`, and `--raw` prints `*x`

Status: resolved
Severity: bug
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
$ printf 'a: &x {k: 1}\nb: *x\n' > anchor.yaml
$ python tools/structo/structo.py anchor.yaml
root: object
  a: object  100%
    k: int  100%  e.g. 1
  b: alias  100%
$ python tools/structo/structo.py anchor.yaml --path b --raw
*x
$ python tools/structo/structo.py anchor.yaml --path b
root: alias
```

Expected (what `yaml.safe_load` returns): `b: object` with `k: int`, and
`--raw` printing `{"k": 1}`. Anchors and merge keys (`<<: *defaults`) are how
docker-compose, GitHub Actions and k8s files share config, so the schema
of those files currently hides whole subtrees. STATUS says YAML scalars are typed
"as `yaml.safe_load` returns them", but aliases do not follow that.

## Why

The event-API walker maps `AliasEvent` to a pseudo-scalar
`("alias", "*" + anchor)` and never replays the anchored subtree.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: aliases replay a bounded recording of the anchored node and `<<` merge keys merge as yaml.safe_load does; pinned by test_yaml_alias_replays_the_anchored_node, structo v0.8.2.
