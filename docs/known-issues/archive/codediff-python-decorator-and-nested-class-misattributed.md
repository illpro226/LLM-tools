# ISS — codediff misattributes Python decorators and nested-class methods

Status: resolved
Severity: bug
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

Base file:

```python
import functools


def alpha(x):
    """Doc."""
    return x + 1


def beta(y, z=2):
    return y * z


class Outer:
    class Inner:
        def m(self, a):
            return a

    def run(self):
        return 2
```

**Adding a decorator** (`@functools.lru_cache` above `def beta`):

```
$ codediff --no-update HEAD~1..HEAD
Behavior changes
  ~ module-level code changed  lib.py:9
```

The decorator changes what `beta` is. Expected: `~ beta()` with
`decorator added`, or at least `body changed`, and not module-level code.

**Changing a nested-class method signature** (`m(self, a)` →
`m(self, a, b=0)`):

```
Behavior changes
  ~ Outer  body changed  lib.py:13
Risk flags: none
```

This is a public method's signature, and it lands under Behavior with no
API entry or risk flag. A body-only edit to `m` prints the same
`~ Outer  body changed` line, so a signature change and a body change
look the same.

## Why

From `repoindex.extract` on the base file:

```
lib.py::beta       line_start=9  line_end=10
lib.py::Outer      line_start=13 line_end=19
lib.py::Outer.run  line_start=18 line_end=19
```

- `line_start` is the `def` line, not the first decorator, so a decorator
  line falls outside every span and reads as module-level.
- `Outer.Inner` and `Outer.Inner.m` are not extracted at all (only one
  level of methods), so their changes fall to the enclosing `Outer`.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: decorator lines above a header now belong to the symbol (`decorator added/removed` entry, API for public symbols), and defs nested below repoindex's one method level are read from indentation inside the changed class, so `Outer.Inner.m` signature/body/add/remove changes are named; regression tests `test_added_decorator_is_attributed_to_its_function`, `test_nested_class_method_signature_is_an_api_change`, `test_nested_class_method_body_edit_names_the_method`, codediff v0.6.8. Root cause (one level of methods) remains in repoindex.
