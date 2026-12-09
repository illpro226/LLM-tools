#!/usr/bin/env python3
"""Fail when AGENTS.md describes an environment that is not this one.

The Commands block is the first thing a cold agent trusts, and a command whose
tool is not installed costs a failed call plus a discovery detour - exactly the
tax the root file exists to remove. This is the check that can return "no".

    python scripts/check_env.py [root] [--require LABEL ...]

Checks, in order:
  1. AGENTS.md has a non-empty '## Environment' section with no placeholders.
  2. No command in the Commands block holds a `<blank>` to fill in.
  3. Every executable named in the Commands block resolves on PATH.
  4. Every repo-relative path operand in those commands exists.
  5. A project tool (`cargo test`, `npm test`) finds its manifest where it runs.
  6. A command run through a wrapper that moves it to another environment -
     today only `wsl -d DISTRO -- bash -lc "..."` - finds every tool the quoted
     script names *inside* that environment. PATH here says nothing about it:
     `wsl` resolving does not mean `cargo` exists in the distro.

--require LABEL (repeatable) also fails when that label's line in the Commands
block is missing, TODO or '(none...)'. Without it those honest-absence values
are skipped, so a fresh scaffold passes. Once code exists, `--require test` is
the done gate: a project whose test command is still TODO is not done.

Stdlib only. Exit 0 clean, 1 on any finding.
"""
from __future__ import annotations

import argparse
import os
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path

PLACEHOLDER_RE = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*$")
FENCE_RE = re.compile(r"^\s*```")
COMMAND_RE = re.compile(r"^([a-z][a-z0-9_-]*):\s+(.*?)\s*$")

# A value that is honestly absent. Neither is a command, so neither is checked.
NOT_A_COMMAND = ("TODO", "(none")

# Shell builtins are not programs and never resolve on PATH. `cd backend &&
# npm test` is the ordinary shape of a command in any multi-package repo, so
# treating `cd` as a missing tool would fail every monorepo that exists.
SHELL_BUILTINS = {
    "cd", "export", "set", "unset", "source", ".", "exec", "eval",
    "true", "false", ":", "alias", "umask", "pushd", "popd",
}

# Segment separators. Each segment runs its own program and is checked.
SEGMENT_RE = re.compile(r"&&|\|\||;|\|")

# A shell word: quoted runs and bare characters up to whitespace. Quotes are
# removed afterwards, so `"scripts/my tool.py"` is one operand, not two.
WORD_RE = re.compile(r"""(?:"[^"]*"|'[^']*'|\S)+""")

# `cargo run -- <file.ans>` is a blank for the reader to fill, so the command
# cannot be pasted as written. A name must sit directly inside the brackets:
# `< in.txt`, `2>&1`, `<<EOF` and `<(sort a)` are shell, not blanks.
BLANK_RE = re.compile(r"<[A-Za-z_][^<>\s]*>")

# Tools that refuse to run a project they cannot find, and the subcommands that
# certainly need one. Each tool looks for its manifest where it runs and then in
# every parent, so that is where this looks. `cargo new`, `npm init` and the like
# make or fetch things and run anywhere; a subcommand not listed is skipped,
# not guessed at. Found when a kickoff listed five cargo commands and no
# Cargo.toml existed, and the gate passed all five.
NEEDS_MANIFEST = {
    "cargo": ("Cargo.toml", {
        "build", "b", "check", "c", "run", "r", "test", "t", "bench", "doc",
        "d", "clippy", "fmt", "fetch", "update", "tree", "clean", "fix",
        "add", "remove", "package", "publish", "metadata",
    }),
    "npm": ("package.json", {
        "test", "t", "tst", "run", "run-script", "start", "stop", "restart", "ci",
    }),
    "pnpm": ("package.json", {"test", "t", "run", "start"}),
    "yarn": ("package.json", {"test", "run", "start"}),
}

# Flags that point the tool at a project somewhere else. Where that is, the
# tool says, not the directory the command runs in.
ELSEWHERE_FLAGS = {"--manifest-path", "--prefix", "--cwd", "--dir", "-C"}


def heading_key(heading: str) -> str:
    """The heading's subject, with any trailing gloss dropped.

    Headings in this file carry an explanatory tail ("Environment - what a cold
    agent would otherwise have to discover"); the subject identifies
    the section."""
    text = re.split("\\s+[-\u2013\u2014:]\\s+", heading.strip(), maxsplit=1)[0]
    return " ".join(text.lower().split())


def environment_block(body: str) -> list[str] | None:
    """Lines of the '## Environment' section, or None if there is no such
    section. Comments and blanks dropped, so an empty section reads as empty."""
    out: list[str] | None = None
    inside = False
    for line in body.splitlines():
        m = HEADING_RE.match(line)
        if m:
            inside = heading_key(m.group(1)) == "environment"
            if inside:
                out = []
            continue
        if not inside or out is None:
            continue
        text = line.strip()
        if not text or text.startswith("<!--") or FENCE_RE.match(line):
            continue
        out.append(text)
    return out


def command_lines(body: str) -> list[tuple[str, str]]:
    """(label, command) for every 'label: command' line inside a fenced block.

    Fenced, because prose elsewhere in the file uses the same colon shape and
    is not meant to be run."""
    out: list[tuple[str, str]] = []
    fenced = False
    for line in body.splitlines():
        if FENCE_RE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            continue
        m = COMMAND_RE.match(line)
        if m and not m.group(2).startswith(NOT_A_COMMAND):
            out.append((m.group(1), m.group(2)))
    return out


def required_findings(body: str, required: list[str]) -> list[str]:
    """One finding per required label whose Commands-block line is missing,
    TODO or '(none...)'. Absent and honestly-absent both fail: the caller
    asked for a command that runs, and neither is one."""
    declared: dict[str, str] = {}
    fenced = False
    for line in body.splitlines():
        if FENCE_RE.match(line):
            fenced = not fenced
        elif fenced:
            m = COMMAND_RE.match(line)
            if m:
                declared.setdefault(m.group(1), m.group(2))
    out: list[str] = []
    for label in required:
        value = declared.get(label)
        if value is None:
            out.append(
                f"required command '{label}' is missing from the Commands "
                f"block - add a line '{label}: <command that runs as written>'"
            )
        elif value.startswith(NOT_A_COMMAND):
            out.append(
                f"required command '{label}' is still '{value}' - replace it "
                f"with the command that runs it, as written"
            )
    return out


def segments(command: str) -> list[str]:
    """The command split at `&&`, `||`, `;` and `|` - outside quotes only.

    `python -c "import a; a.run()"` runs one program. Splitting inside the
    quotes invented a second one called `a.run()"` and failed it for not
    being on PATH."""
    out: list[str] = []
    start, quote, i = 0, None, 0
    while i < len(command):
        c = command[i]
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        else:
            m = SEGMENT_RE.match(command, i)
            if m:
                out.append(command[start:i])
                i = start = m.end()
                continue
        i += 1
    out.append(command[start:])
    return out


def words(segment: str) -> list[str]:
    """Shell words with their quotes removed, leading VAR=value dropped -
    that is environment, not the program."""
    out = [re.sub("[\"']", "", w) for w in WORD_RE.findall(segment)]
    while out and "=" in out[0].split("/")[0]:
        out.pop(0)
    return out


def executable(command: str) -> str | None:
    """The program a command segment invokes, or None if there isn't one."""
    found = words(command)
    return found[0] if found else None


def programs(command: str) -> list[str]:
    """Every program a command actually runs, builtins excluded.

    A command is commonly a chain - `cd backend && npm install && npm test`.
    Checking only the first token would check `cd` and miss `npm` entirely."""
    out = []
    for segment in segments(command):
        exe = executable(segment)
        if exe is None or exe in SHELL_BUILTINS:
            continue
        out.append(exe)
    return out


def names_a_path(token: str) -> bool:
    """Does this word name a file in the repo? Flags, globs, package specs
    (`./...`, `src/**`, `@scope/pkg`), URLs and paths through a variable or
    `~` carry a slash too, and none of them is a lookup here."""
    if token.startswith(("-", "@", "~")) or "=" in token or "*" in token:
        return False
    if "://" in token or "$" in token:
        return False
    return "/" in token and not token.endswith("...")


def located_segments(command: str) -> list[tuple[str | None, list[str]]]:
    """(directory, words) for each segment, the directory relative to the root
    and followed past `cd`: after `cd backend`, the next segment runs in
    backend. Once a `cd` goes where this cannot follow - `cd $DIR`, `cd -`, an
    absolute path - the directory is None; a guess would be a false finding."""
    out: list[tuple[str | None, list[str]]] = []
    base: str | None = ""
    for segment in segments(command):
        found = words(segment)
        if found[:1] == ["cd"]:
            target = found[1] if len(found) > 1 else ""
            if (base is None or not target or ":" in target
                    or target.startswith(("$", "~", "-", "/", "\\"))):
                base = None
            else:
                base = posixpath.normpath(posixpath.join(base, target))
            continue
        out.append((base, found))
    return out


def path_operands(command: str) -> list[str]:
    """Repo paths the command names, resolved where it runs them: after
    `cd backend`, `tests/unit` means backend/tests/unit.

    A program given as a path (`./scripts/test.sh`) is included. It is a file
    that must exist where the command runs it, not a name to find on PATH."""
    out: list[str] = []
    for base, found in located_segments(command):
        if base is None:
            continue
        out.extend(posixpath.join(base, t) for t in found if names_a_path(t))
    return out


def blanks(command: str) -> list[str]:
    """Every `<blank>` the reader would have to fill before running it."""
    return BLANK_RE.findall(command)


def missing_manifests(root: Path, command: str) -> list[tuple[str, str, str]]:
    """(call, manifest, directory) for each segment that runs a project tool
    with no manifest where it runs or above - `('cargo test', 'Cargo.toml',
    '.')`. Such a command was written before the project existed, and every
    agent that trusts it pays a failed call to find that out."""
    out: list[tuple[str, str, str]] = []
    for base, found in located_segments(command):
        if base is None or not found or found[0] not in NEEDS_MANIFEST:
            continue
        manifest, needing = NEEDS_MANIFEST[found[0]]
        args = found[1:]
        if any(a.split("=", 1)[0] in ELSEWHERE_FLAGS for a in args):
            continue
        sub = next((a for a in args if not a.startswith(("-", "+"))), None)
        if sub not in needing:
            continue
        here = Path(os.path.normpath(root / base))
        if not any((d / manifest).is_file() for d in (here, *here.parents)):
            out.append((f"{found[0]} {sub}", manifest, base or "."))
    return out


# A wrapper runs its quoted script somewhere else, so resolving the wrapper on
# PATH proves nothing about the tools inside it. Each entry is
# (name, pattern, probe): the pattern captures (context, script) from the whole
# command, the probe asks "is this tool there?" in that context. Another wrapper
# (`docker exec`, `ssh host`) is one more entry and one more probe, not a rewrite.
WSL_RE = re.compile(r"""^wsl\s+(?:-d\s+(\S+)\s+)?--\s+bash\s+-lc\s+"(.*)"\s*$""")


def wsl_has(distro: str | None, tool: str) -> bool:
    """Is `tool` on the login-shell PATH inside WSL (with cargo's env sourced)?
    Any failure to ask, including a hang, counts as 'not there'."""
    cmd = ["wsl"] + (["-d", distro] if distro else []) + [
        "--", "bash", "-lc", f". ~/.cargo/env 2>/dev/null; command -v {tool}"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


WRAPPERS = (("wsl", WSL_RE, wsl_has),)


def wrapped_tools(command: str) -> tuple[str, str | None, list[str]] | None:
    """(wrapper, context, tools) for a command a known wrapper runs elsewhere,
    else None. Tools are the programs the quoted script runs, builtins and
    paths excluded."""
    for name, pattern, _probe in WRAPPERS:
        m = pattern.match(command)
        if m:
            return name, m.group(1), [
                p for p in programs(m.group(2)) if "/" not in p]
    return None


def check(root: Path, which=shutil.which, require=(), in_wsl=wsl_has) -> list[str]:
    """Return one line per finding. `which` is injected so the rule is
    testable without depending on what happens to be installed."""
    probes = {"wsl": in_wsl}  # the injected probe, so tests never call real wsl
    findings: list[str] = []
    agents = root / "AGENTS.md"
    if not agents.is_file():
        return ["AGENTS.md is missing"]

    body = agents.read_text(encoding="utf-8")
    findings.extend(required_findings(body, list(require)))

    block = environment_block(body)
    if block is None:
        findings.append(
            "AGENTS.md has no 'Environment' section - an agent cannot know "
            "which interpreter to use, or what is enforced for it"
        )
    elif not block:
        findings.append(
            "AGENTS.md section 'Environment' is empty - 'nothing special' is a "
            "claim worth writing, silence is not"
        )
    else:
        for line in block:
            for m in PLACEHOLDER_RE.finditer(line):
                findings.append(
                    f"AGENTS.md 'Environment' still holds an unresolved "
                    f"placeholder: {m.group(1)}"
                )

    for label, command in command_lines(body):
        for blank in blanks(command):
            findings.append(
                f"command '{label}' has a {blank} to fill in - a command must "
                f"run as written; keep a runnable form here and describe the "
                f"parameterised one in prose: {command}"
            )
        found = programs(command)
        if not found:
            findings.append(f"command '{label}' names no program: {command}")
            continue
        for exe in found:
            if "/" in exe:
                continue  # a path, checked below where the command runs it
            if which(exe) is None:
                findings.append(
                    f"command '{label}' needs '{exe}', which is not on PATH: {command}"
                )
        inside = wrapped_tools(command)
        # Only when the wrapper itself resolves: a missing one is already
        # reported above, and asking it would just say the same thing twice.
        if inside is not None and which(found[0]) is not None:
            wrapper, context, tools = inside
            for tool in tools:
                if not probes[wrapper](context, tool):
                    where = f" distro {context}" if context else ""
                    findings.append(
                        f"command '{label}' needs '{tool}' inside "
                        f"{wrapper.upper()}{where}, and it is not there: "
                        f"{command}"
                    )
        for operand in path_operands(command):
            if not (root / operand).exists():
                findings.append(
                    f"command '{label}' points at a path that does not exist: {operand}"
                )
        for call, manifest, where in missing_manifests(root, command):
            findings.append(
                f"command '{label}' runs '{call}' with no {manifest} in "
                f"'{where}' or any parent - it cannot run until that project "
                f"exists: {command}"
            )
    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check AGENTS.md against this machine.")
    ap.add_argument("root", nargs="?", default=".", type=Path)
    ap.add_argument("--require", action="append", default=[], metavar="LABEL",
                    help="fail if this Commands-block label is missing, TODO "
                         "or (none...); repeatable, e.g. --require test")
    args = ap.parse_args(argv)

    root = args.root.resolve()
    findings = check(root, require=args.require)
    if findings:
        print("FAIL - AGENTS.md does not match this environment:",
              *findings, sep="\n  ", file=sys.stderr)
        return 1
    print(f"OK - {root.name}: environment stated, commands runnable.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
