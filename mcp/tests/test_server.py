"""Tests for the MCP adapter: protocol handshake, CLI parity, errors, budget."""

import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
MCP_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(MCP_DIR)
SERVER = os.path.join(MCP_DIR, "server.py")
sys.path.insert(0, MCP_DIR)

import server  # noqa: E402

# tools/list rides in every request; ADR 0004 asks for "well under ~1k".
SCHEMA_TOKEN_BUDGET = 800


@pytest.fixture
def data_file(tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps({"name": "x", "items": [{"id": 1}, {"id": 2}]}),
                    encoding="utf-8")
    return str(path)


class Session:
    """A live server subprocess spoken to one JSON-RPC line at a time."""

    def __init__(self, cwd=ROOT):
        self.proc = subprocess.Popen(
            [sys.executable, SERVER], cwd=cwd, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.next_id = 0

    def send(self, message):
        self.proc.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def request(self, method, params=None):
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        reply = json.loads(self.proc.stdout.readline())
        assert reply["id"] == self.next_id
        return reply

    def call(self, name, arguments):
        return self.request("tools/call",
                            {"name": name, "arguments": arguments})["result"]

    def close(self):
        if self.proc.stdin.closed:
            return b""
        self.proc.stdin.close()
        rest = self.proc.stdout.read()
        self.proc.wait(timeout=10)
        self.proc.stdout.close()
        self.proc.stderr.close()
        return rest


@pytest.fixture
def session():
    s = Session()
    s.request("initialize", {"protocolVersion": "2025-06-18",
                             "capabilities": {},
                             "clientInfo": {"name": "test", "version": "0"}})
    s.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    yield s
    s.close()


def cli(name, *argv, cwd=ROOT):
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "tools", name, name + ".py")]
        + list(argv), cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True)
    out = proc.stdout + (proc.stderr if proc.returncode else b"")
    return out.decode("utf-8", "replace"), proc.returncode


# --- handshake -------------------------------------------------------------

def test_initialize_echoes_a_supported_version():
    s = Session()
    reply = s.request("initialize", {"protocolVersion": "2024-11-05"})
    assert reply["result"]["protocolVersion"] == "2024-11-05"
    assert reply["result"]["capabilities"] == {"tools": {}}
    assert reply["result"]["serverInfo"]["name"] == "llm-tools"
    s.close()


def test_initialize_offers_latest_for_an_unknown_version():
    s = Session()
    reply = s.request("initialize", {"protocolVersion": "1999-01-01"})
    assert reply["result"]["protocolVersion"] == server.PROTOCOL_VERSIONS[0]
    s.close()


def test_handshake_lists_and_calls_all_four(session, data_file):
    tools = session.request("tools/list")["result"]["tools"]
    assert [t["name"] for t in tools] == ["xread", "sgrep", "structo",
                                          "gitbrief"]
    calls = {
        "xread": {"files": ["mcp/server.py"], "headings": True},
        "sgrep": {"pattern": "PROTOCOL_VERSIONS", "paths": ["mcp"],
                  "files_only": True},
        "structo": {"file": data_file},
        "gitbrief": {"view": "log", "n": 2},
    }
    for name, arguments in calls.items():
        result = session.call(name, arguments)
        assert result["isError"] is False, (name, result)
        assert result["content"][0]["type"] == "text"
        assert result["content"][0]["text"].strip(), name


def test_ping_and_notifications_get_no_extra_output(session):
    assert session.request("ping")["result"] == {}
    session.send({"jsonrpc": "2.0", "method": "notifications/cancelled",
                  "params": {"requestId": 99}})
    assert session.request("ping")["result"] == {}  # ids still line up
    assert session.close() == b""


# --- parity: MCP text == direct CLI stdout ----------------------------------

PARITY = [
    ("xread", {"files": ["mcp/server.py"], "symbol": ["build_argv"]},
     ["--symbol", "build_argv", "mcp/server.py"]),
    ("xread", {"files": ["AGENTS.md"], "query": "environment", "top": 1,
               "max_tokens": 80},
     ["--query", "environment", "--top", "1", "--max-tokens", "80",
      "AGENTS.md"]),
    ("sgrep", {"pattern": "def ", "paths": ["mcp"], "ignore_case": True,
               "glob": ["*.py"], "context": 1, "max_tokens": 200},
     ["-i", "-g", "*.py", "-C", "1", "--max-tokens", "200", "def ", "mcp"]),
    ("sgrep", {"pattern": "-32601", "paths": ["mcp/server.py"],
               "counts_only": True},
     ["--counts-only", "--", "-32601", "mcp/server.py"]),
    ("gitbrief", {}, []),
    ("gitbrief", {"view": "log", "n": 3, "max_tokens": 100},
     ["log", "-n", "3", "--max-tokens", "100"]),
    ("gitbrief", {"view": "show", "args": ["AGENTS.md"]},
     ["show", "AGENTS.md"]),
    ("gitbrief", {"view": "show", "args": ["no/such/file"]},
     ["show", "no/such/file"]),
]


@pytest.mark.parametrize("name,arguments,argv", PARITY,
                         ids=[p[0] + "-" + str(i) for i, p in
                              enumerate(PARITY)])
def test_parity_with_cli(session, name, arguments, argv):
    expected, code = cli(name, *argv)
    result = session.call(name, arguments)
    assert result["isError"] is (code != 0)
    assert result["content"][0]["text"] == expected


def test_structo_parity_with_flags(session, data_file):
    arguments = {"file": data_file, "path": "items", "sample": 1}
    expected, _ = cli("structo", "--path", "items", "--sample", "1",
                      data_file)
    assert session.call("structo", arguments)["content"][0]["text"] == expected
    raw, _ = cli("structo", "--path", "name", "--raw", data_file)
    result = session.call("structo", {"file": data_file, "path": "name",
                                      "raw": True})
    assert result["content"][0]["text"] == raw  # CRLF on Windows, verbatim
    assert raw.strip() == "x"


def test_cwd_argument_runs_the_tool_there(session, tmp_path):
    (tmp_path / "only_here.md").write_text("# Only here\n", encoding="utf-8")
    expected, _ = cli("xread", "only_here.md", cwd=str(tmp_path))
    result = session.call("xread", {"files": ["only_here.md"],
                                    "cwd": str(tmp_path)})
    assert result["isError"] is False
    assert result["content"][0]["text"] == expected


def test_build_argv_mapping():
    assert server.build_argv("sgrep", {
        "pattern": "x", "type": ["py", "md"], "word": True,
        "fixed_strings": False}) == ["-w", "--type=py", "--type=md", "--", "x"]
    assert server.build_argv("gitbrief", {"view": "pr", "args": ["main"],
                                          "max_tokens": 0}) == [
        "pr", "--max-tokens=0", "--", "main"]
    assert server.build_argv("gitbrief", {"view": "log", "n": 5}) == [
        "log", "-n5"]


# --- error paths ------------------------------------------------------------

def test_cli_failure_returns_its_own_text_with_is_error(session, tmp_path):
    missing = str(tmp_path / "nope.json")
    expected, code = cli("structo", missing)  # its stdout + stderr
    assert code != 0 and "nope.json" in expected
    result = session.call("structo", {"file": missing})
    assert result["isError"] is True
    assert result["content"][0]["text"] == expected


def test_cli_usage_error_is_passed_through(session):
    result = session.call("xread", {"files": ["AGENTS.md"], "lines": "x-y"})
    assert result["isError"] is True
    assert "bad --lines 'x-y'" in result["content"][0]["text"]


def test_gitbrief_log_flags_only_work_with_view_log(session):
    # n/grep/author are `gitbrief log` flags; the adapter adds no routing,
    # so outside view "log" the CLI's own usage error comes back.
    assert session.call("gitbrief", {"view": "log", "n": 2})["isError"] is False
    expected, code = cli("gitbrief", "-n3")
    assert code != 0
    result = session.call("gitbrief", {"n": 3})
    assert result["isError"] is True
    assert result["content"][0]["text"] == expected
    gitbrief = [t for t in server.TOOLS if t["name"] == "gitbrief"][0]
    assert "n/grep/author: log only" in gitbrief["description"]


def test_missing_cwd_is_a_tool_error(session, tmp_path):
    result = session.call("xread", {"files": ["a"],
                                    "cwd": str(tmp_path / "absent")})
    assert result["isError"] is True
    # it names the argument and the path, not a bare WinError 267 (v0.1.3)
    assert result["content"][0]["text"] == (
        "mcp: cwd: %s: not a directory" % (tmp_path / "absent"))


@pytest.mark.parametrize("message", [
    {"jsonrpc": "2.0", "id": None, "method": "ping"},
    {"jsonrpc": "2.0", "id": True, "method": "ping"},
    {"jsonrpc": "2.0", "id": {"a": 1}, "method": "ping"},
    {"jsonrpc": "2.0", "id": 1.5, "method": "ping"},
    {"id": 1, "method": "ping"},
    {"jsonrpc": "1.0", "id": 1, "method": "ping"},
    {"jsonrpc": "2.0", "id": None, "method": "tools/call",
     "params": {"name": "xread", "arguments": {"files": ["a"]}}},
])
def test_invalid_envelopes_are_rejected(message):
    """These were answered as valid and echoed the id (v0.1.3)."""
    assert server.handle(message) == {
        "jsonrpc": "2.0", "id": None,
        "error": {"code": -32600, "message": "invalid request"}}


def test_string_ids_are_valid():
    assert server.handle({"jsonrpc": "2.0", "id": "a", "method": "ping"}) \
        == {"jsonrpc": "2.0", "id": "a", "result": {}}


def test_protocol_errors(session):
    unknown = session.request("tools/call", {"name": "repomap",
                                             "arguments": {}})
    assert unknown["error"]["code"] == -32602
    extra = session.request("tools/call", {"name": "xread",
                                           "arguments": {"files": ["a"],
                                                         "bogus": 1}})
    assert extra["error"]["code"] == -32602
    assert "bogus" in extra["error"]["message"]
    missing = session.request("tools/call", {"name": "sgrep",
                                             "arguments": {}})
    assert missing["error"]["code"] == -32602
    assert session.request("resources/list")["error"]["code"] == -32601
    session.proc.stdin.write(b"{not json\n")
    session.proc.stdin.flush()
    parse = json.loads(session.proc.stdout.readline())
    assert parse["error"]["code"] == -32700 and parse["id"] is None


def test_handle_line_batch_and_invalid():
    replies = server.handle_line(json.dumps([
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"}]))
    assert replies == [{"jsonrpc": "2.0", "id": 1, "result": {}}]
    assert server.handle_line("[]")["error"]["code"] == -32600
    assert server.handle_line('{"id": 3}')["error"]["code"] == -32600
    assert server.handle_line('{"id": 3, "result": {}}') is None


def test_malformed_params_get_errors_and_the_server_keeps_serving(session):
    # each of these used to raise out of handle() and end the process
    assert session.request("initialize", "x")["error"]["code"] == -32602
    assert session.request("tools/call", [1])["error"]["code"] == -32602
    for name in (["x"], {}, "\ud800"):
        reply = session.request("tools/call", {"name": name, "arguments": {}})
        assert reply["error"]["code"] == -32602
    for args in ({"files": ["a\x00b"]}, {"files": ["a"], "cwd": "a\x00b"}):
        assert session.call("xread", args)["isError"] is True
    assert session.request("ping")["result"] == {}


@pytest.mark.parametrize("name,arguments", [
    ("sgrep", {"pattern": "PROTOCOL_VERSIONS", "paths": ["mcp"],
               "ignore_case": 1}),
    ("sgrep", {"pattern": "x", "files_only": "false"}),
    ("xread", {"files": ["mcp/server.py"], "lines": "20-22", "scope": "true"}),
    ("xread", {"files": ["mcp/server.py"], "headings": 0}),
    ("xread", {"files": ["mcp/server.py"], "query": ["a", "b"]}),
    ("xread", {"files": "mcp/server.py"}),
    ("xread", {"files": [1]}),
    ("xread", {"files": ["a"], "top": True}),
    ("gitbrief", {"view": "show", "args": "AGENTS.md"}),
    ("gitbrief", {"view": "blame"}),
])
def test_wrong_argument_types_are_rejected(session, name, arguments):
    reply = session.request("tools/call", {"name": name,
                                           "arguments": arguments})
    assert reply["error"]["code"] == -32602, reply


def test_non_object_arguments_are_rejected(session):
    for arguments in ("", [], 0):
        reply = session.request("tools/call", {"name": "gitbrief",
                                               "arguments": arguments})
        assert reply["error"]["code"] == -32602


def test_option_values_starting_with_dash_reach_the_cli(session):
    result = session.call("xread", {"files": ["mcp/server.py"],
                                    "query": "-flags"})
    expected, _ = cli("xread", "--query=-flags", "mcp/server.py")
    assert result["content"][0]["text"] == expected
    assert "expected one argument" not in expected
    assert session.call("xread", {"files": ["mcp/server.py"],
                                  "symbol": ["-x"]})["isError"] is True
    log = session.call("gitbrief", {"view": "log", "grep": "-fix", "n": 2})
    assert log["isError"] is False, log


def test_gitbrief_args_are_positionals(session, tmp_path):
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "-x.md").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", "-x.md"], cwd=tmp_path, check=True)
    subprocess.run(git + ["commit", "-qm", "i"], cwd=tmp_path, check=True)
    (tmp_path / "-x.md").write_text("a\nb\n", encoding="utf-8")
    expected, code = cli("gitbrief", "show", "--", "-x.md", cwd=str(tmp_path))
    assert code == 0 and "-x.md" in expected
    for view in ("show", "hunks"):
        result = session.call("gitbrief", {"view": view, "args": ["-x.md"],
                                           "cwd": str(tmp_path)})
        assert result["isError"] is False, result
        assert "-x.md" in result["content"][0]["text"]
    shown = session.call("gitbrief", {"view": "show", "args": ["-x.md"],
                                      "cwd": str(tmp_path)})
    assert shown["content"][0]["text"] == expected
    # args can no longer smuggle in flags the schema does not offer
    helped = session.call("gitbrief", {"view": "pr", "args": ["-h"]})
    assert "show this help message" not in helped["content"][0]["text"]


def test_hung_call_is_killed_with_its_partial_output(tmp_path, monkeypatch):
    fake = tmp_path / "tools" / "xread"
    fake.mkdir(parents=True)
    (fake / "xread.py").write_text(
        "import sys, time\n"
        "sys.stdout.write('partial\\n'); sys.stdout.flush()\n"
        "time.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(server, "ROOT", str(tmp_path))
    monkeypatch.setattr(server, "CALL_TIMEOUT", 1)
    reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "xread",
                                      "arguments": {"files": ["a"]}}})
    result = reply["result"]
    assert result["isError"] is True
    text = result["content"][0]["text"].replace("\r\n", "\n")
    assert text == "partial\nmcp: xread killed after 1s\n"


# --- budget -----------------------------------------------------------------

def test_schema_token_budget():
    # tokq's heuristic estimator (bytes/3.7), on tools/list as it is sent
    size = len(json.dumps(server.TOOLS).encode("utf-8"))
    assert size / 3.7 < SCHEMA_TOKEN_BUDGET, size / 3.7
