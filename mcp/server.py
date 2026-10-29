#!/usr/bin/env python3
"""MCP stdio server exposing the core four LLM-tools (docs/decisions/0004).

JSON-RPC 2.0, one message per line on stdin/stdout. Each tool is a thin
passthrough: the call's arguments become CLI flags, the CLI runs as
`sys.executable tools/<name>/<name>.py`, and its stdout comes back
verbatim as text content. A nonzero exit returns the CLI's own stdout and
stderr with isError true. No logic, reformatting or state of its own.

The tools run in the server's working directory (the client's launch
directory) unless a call passes `cwd`.

Stdlib only. Nothing but protocol is written to stdout.
"""

import json
import os
import subprocess
import sys

__version__ = "0.1.1"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

_S = {"type": "string"}
_I = {"type": "integer"}
_B = {"type": "boolean"}
_SA = {"type": "array", "items": _S}
_CWD = {"type": "string", "description": "default: server cwd"}
_MAX = {"type": "integer", "description": "output cap; 0 = unbounded"}


def _tool(name, description, properties, required=()):
    # unknown keys are rejected in _check_args, not via additionalProperties:
    # the schemas ride in every request, so each byte is paid per turn
    schema = {"type": "object", "properties": properties}
    if required:
        schema["required"] = list(required)
    return {"name": name, "description": description, "inputSchema": schema}


TOOLS = [
    _tool("xread",
          "Targeted file excerpts instead of whole files. No mode = headings.",
          {"files": _SA, "symbol": _SA, "lines": dict(_S, description="A-B"),
           "scope": _B, "query": _S, "top": _I, "headings": _B,
           "max_tokens": _MAX, "cwd": _CWD},
          ["files"]),
    _tool("sgrep",
          "Ranked, deduplicated ripgrep digest.",
          {"pattern": _S, "paths": _SA, "ignore_case": _B,
           "fixed_strings": _B, "word": _B, "type": _SA, "glob": _SA,
           "context": _I, "files_only": _B, "counts_only": _B,
           "no_collapse": _B, "max_tokens": _MAX, "cwd": _CWD},
          ["pattern"]),
    _tool("structo",
          "Schema/shape of a data file (json/jsonl/yaml/toml/csv/tsv/xml/log).",
          {"file": _S, "format": _S, "path": dict(_S, description="a.b[0].c"),
           "raw": _B, "select": dict(_S, description="f1,f2 -> TSV"),
           "sample": _I, "max_tokens": _MAX, "cwd": _CWD},
          ["file"]),
    _tool("gitbrief",
          "Git views. No view = branch, status, diffstat, recent commits. "
          "n/grep/author: log only.",
          {"view": dict(_S, enum=["hunks", "show", "log", "pr"]),
           "args": dict(_SA, description="hunks: FILEs; show: FILE|COMMIT; "
                                         "pr: BASE"),
           "n": _I, "grep": _S, "author": _S, "max_tokens": _MAX,
           "cwd": _CWD}),
]
_SCHEMAS = {t["name"]: t["inputSchema"] for t in TOOLS}

# argument -> CLI flag, per tool; booleans become bare flags, lists repeat.
_FLAGS = {
    "xread": {"symbol": "--symbol", "lines": "--lines", "scope": "--scope",
              "query": "--query", "top": "--top", "headings": "--headings",
              "max_tokens": "--max-tokens"},
    "sgrep": {"ignore_case": "-i", "fixed_strings": "-F", "word": "-w",
              "type": "-t", "glob": "-g", "context": "-C",
              "files_only": "--files-only", "counts_only": "--counts-only",
              "no_collapse": "--no-collapse", "max_tokens": "--max-tokens"},
    "structo": {"format": "--format", "path": "--path", "raw": "--raw",
                "select": "--select", "sample": "--sample",
                "max_tokens": "--max-tokens"},
    "gitbrief": {"n": "-n", "grep": "--grep", "author": "--author",
                 "max_tokens": "--max-tokens"},
}
_POSITIONAL = {"xread": ("files",), "sgrep": ("pattern", "paths"),
               "structo": ("file",), "gitbrief": ()}


def _flags(name, args):
    out = []
    for key, flag in _FLAGS[name].items():
        if key not in args:
            continue
        value = args[key]
        if value is True:
            out.append(flag)
        elif value is False or value is None:
            continue
        elif isinstance(value, list):
            for item in value:
                out += [flag, str(item)]
        else:
            out += [flag, str(value)]
    return out


def build_argv(name, args):
    """The CLI argv (after the interpreter and script) for one tool call."""
    argv = []
    if name == "gitbrief" and args.get("view"):
        argv.append(args["view"])
    argv += _flags(name, args)
    if name == "gitbrief":
        return argv + [str(a) for a in args.get("args", [])]
    positional = []
    for key in _POSITIONAL[name]:
        value = args.get(key)
        if isinstance(value, list):
            positional += [str(v) for v in value]
        elif value is not None:
            positional.append(str(value))
    # `--` keeps a pattern or path that starts with `-` from reading as a flag
    return argv + ["--"] + positional


def run_tool(name, args):
    script = os.path.join(ROOT, "tools", name, name + ".py")
    proc = subprocess.run(
        [sys.executable, script] + build_argv(name, args),
        cwd=args.get("cwd") or None, stdin=subprocess.DEVNULL,
        capture_output=True)
    out = proc.stdout.decode("utf-8", "replace")
    if proc.returncode == 0:
        return out, False
    return out + proc.stderr.decode("utf-8", "replace"), True


def _check_args(name, args):
    """Reason the arguments do not fit the schema, or None."""
    if not isinstance(args, dict):
        return "arguments must be an object"
    schema = _SCHEMAS[name]
    unknown = sorted(set(args) - set(schema["properties"]))
    if unknown:
        return "unknown argument(s) for %s: %s" % (name, ", ".join(unknown))
    missing = [k for k in schema.get("required", ()) if k not in args]
    if missing:
        return "missing required argument(s): %s" % ", ".join(missing)
    return None


class RpcError(Exception):
    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code
        self.message = message


def _initialize(params):
    requested = params.get("protocolVersion")
    version = (requested if requested in PROTOCOL_VERSIONS
               else PROTOCOL_VERSIONS[0])
    return {"protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "llm-tools", "version": __version__}}


def _call(params):
    name = params.get("name")
    if name not in _SCHEMAS:
        raise RpcError(-32602, "unknown tool: %s" % name)
    args = params.get("arguments") or {}
    problem = _check_args(name, args)
    if problem:
        raise RpcError(-32602, problem)
    try:
        text, is_error = run_tool(name, args)
    except OSError as exc:  # e.g. a cwd that does not exist
        text, is_error = str(exc), True
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


METHODS = {
    "initialize": _initialize,
    "ping": lambda params: {},
    "tools/list": lambda params: {"tools": TOOLS},
    "tools/call": _call,
}


def _error(id_, code, message):
    return {"jsonrpc": "2.0", "id": id_,
            "error": {"code": code, "message": message}}


def handle(message):
    """The response object for one decoded message, or None for none."""
    if not isinstance(message, dict) or not isinstance(
            message.get("method"), str):
        if isinstance(message, dict) and ("result" in message
                                          or "error" in message):
            return None  # a response to us; we send no requests
        return _error(message.get("id") if isinstance(message, dict)
                      else None, -32600, "invalid request")
    is_notification = "id" not in message
    method = METHODS.get(message["method"])
    if is_notification:
        return None  # notifications/initialized, cancelled, ...: no reply
    if method is None:
        return _error(message["id"], -32601,
                      "method not found: %s" % message["method"])
    params = message.get("params") or {}
    try:
        result = method(params)
    except RpcError as exc:
        return _error(message["id"], exc.code, exc.message)
    return {"jsonrpc": "2.0", "id": message["id"], "result": result}


def handle_line(line):
    """The response for one input line, or None."""
    try:
        message = json.loads(line)
    except ValueError:
        return _error(None, -32700, "parse error")
    if isinstance(message, list):
        if not message:
            return _error(None, -32600, "invalid request")
        replies = [r for r in (handle(m) for m in message) if r is not None]
        return replies or None
    return handle(message)


def main():
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    out = sys.stdout.buffer
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        reply = handle_line(line)
        if reply is not None:
            out.write(json.dumps(reply, ensure_ascii=False).encode("utf-8")
                      + b"\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
