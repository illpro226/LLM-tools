import io
import os
import shutil
import subprocess
import sys

import pytest

import gitbrief

from conftest import g

pytestmark = pytest.mark.skipif(shutil.which("git") is None,
                                reason="git not on PATH")


def run(argv, capsys):
    code = gitbrief.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def ok(argv, capsys):
    code, out, err = run(argv, capsys)
    assert code == 0, err
    return out


def snapshot(repo):
    """Repo state fingerprint: HEAD + full porcelain status."""
    head = g(repo, "rev-parse", "--verify", "-q", "HEAD")
    status = g(repo, "status", "--porcelain=v1", "--untracked-files=all")
    return head + status


# ------------------------------------------------------------ default view

def test_default_branch_and_drift(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok([], capsys)
    assert out.splitlines()[0] == \
        "branch main → origin/main (ahead 2, behind 1)"


def test_default_status_diffstat_table(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok([], capsys)
    assert "staged (1 file, +4 -0):" in out
    assert "unstaged (2 files, +2 -1):" in out
    assert "untracked (1 file, +3 -0):" in out
    lines = [" ".join(l.split()) for l in out.splitlines()]
    assert "M a.py +4 -0" in lines         # staged row
    assert "M a.py +1 -1" in lines         # unstaged row
    assert "M b.txt +1 -0" in lines
    assert "? notes.txt +3 -0" in lines


def test_default_last_five_commits(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok([], capsys)
    tail = out[out.index("last commits:"):].splitlines()[1:]
    assert len(tail) == 5
    assert tail[0] == "  %s ahead two (Test)" % \
        g(repo, "rev-parse", "--short", "HEAD").strip()
    assert "ahead one" in tail[1]
    assert "extend history" in tail[2]
    assert "fix parser bug (Alice)" in tail[3]
    assert "start history" in tail[4]


def test_default_no_commits_repo(tmp_path, monkeypatch, capsys):
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    g(fresh, "init", "-b", "main")
    (fresh / "x.txt").write_text("hello\n")
    monkeypatch.chdir(fresh)
    out = ok([], capsys)
    assert "branch main (no upstream)" in out
    assert "untracked (1 file, +1 -0):" in out
    assert "no commits yet" in out


def test_default_budget_collapses_table_to_counts(repo, monkeypatch,
                                                  capsys):
    monkeypatch.chdir(repo)
    full_out = ok([], capsys)
    budget = gitbrief._est(full_out.splitlines()) - 5
    out = ok(["--max-tokens", str(budget)], capsys)
    assert gitbrief._est(out.splitlines()) <= budget
    assert "staged (1 file, +4 -0):" in out      # counts survive
    assert "M a.py" not in out                   # rows dropped first


# ------------------------------------------------------------------- hunks

def test_hunks_headers_with_one_context_line(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok(["hunks"], capsys)
    assert "a.py (2 hunks, +5 -1)" in out
    assert "b.txt (1 hunk, +1 -0)" in out
    assert "  @@" in out
    body = [l for l in out.splitlines() if l.startswith("  ")]
    context = [l for l in body if l.startswith("   ")]
    assert context, "1-context-line mode should include context lines"
    # -U1: never two consecutive context lines inside a hunk
    for prev, cur in zip(body, body[1:]):
        assert not (prev.startswith("   ") and cur.startswith("   "))


def test_hunks_file_filter(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok(["hunks", "b.txt"], capsys)
    assert "b.txt (1 hunk" in out
    assert "a.py" not in out


def test_hunks_budget_drops_context_then_bodies(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    full_out = ok(["hunks"], capsys)
    budget = gitbrief._est(full_out.splitlines()) - 3
    out = ok(["hunks", "--max-tokens", str(budget)], capsys)
    assert gitbrief._est(out.splitlines()) <= budget
    assert "(reduced for --max-tokens" in out
    tiny = ok(["hunks", "--max-tokens", "25"], capsys)
    assert gitbrief._est(tiny.splitlines()) <= 25
    assert "a.py (2 hunks, +5 -1)" in tiny       # counts never dropped


# -------------------------------------------------------------------- show

def test_show_matches_raw_git_diff(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok(["show", "b.txt"], capsys)
    raw = g(repo, "diff", "HEAD", "--no-renames", "--", "b.txt")
    assert out.replace("\r\n", "\n") == raw.replace("\r\n", "\n")


def test_show_untracked_errors(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    code, out, err = run(["show", "notes.txt"], capsys)
    assert code == 2
    assert "untracked" in err


def test_show_unchanged_file(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok(["show", "hist.txt"], capsys)
    assert out.strip() == "no changes in hist.txt"


# --------------------------------------------------------------------- log

def test_log_grep(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok(["log", "--grep", "parser"], capsys)
    lines = out.strip().splitlines()
    assert len(lines) == 1
    assert "fix parser bug (Alice)" in lines[0]


def test_log_author(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok(["log", "--author", "Alice"], capsys)
    lines = out.strip().splitlines()
    assert len(lines) == 1
    assert "fix parser bug" in lines[0]


def test_log_count(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    out = ok(["log", "-n", "3"], capsys)
    assert len(out.strip().splitlines()) == 3


def test_log_budget_elides_with_note(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    full_out = ok(["log", "-n", "7"], capsys)
    budget = gitbrief._est(full_out.splitlines()) - 3
    out = ok(["log", "-n", "7", "--max-tokens", str(budget)], capsys)
    assert gitbrief._est(out.splitlines()) <= budget
    assert "more commits elided" in out


# ---------------------------------------------------------------------- pr

def test_pr_commits_and_diffstat(pr_repo, monkeypatch, capsys):
    monkeypatch.chdir(pr_repo)
    out = ok(["pr", "main"], capsys)
    assert out.startswith("pr vs main (merge-base ")
    assert "commits (3):" in out
    for msg in ("rework python symbols", "add ts helper", "add data"):
        assert msg in out
    assert "diffstat (3 files," in out
    lines = [" ".join(l.split()) for l in out.splitlines()]
    mb = g(pr_repo, "merge-base", "main", "HEAD").strip()
    for stat in g(pr_repo, "diff", "--numstat", "--no-renames", mb,
                  "HEAD").splitlines():
        plus, minus, path = stat.split("\t")
        assert "%s +%s -%s" % (path, plus, minus) in lines


def test_pr_changed_symbols(pr_repo, monkeypatch, capsys):
    monkeypatch.chdir(pr_repo)
    out = ok(["pr", "main"], capsys)
    assert "changed symbols (heuristic" in out
    sym = {l.split()[0]: l.strip() for l in out.splitlines()
           if l.startswith("  a.py") or l.startswith("  web.ts")}
    assert "+gamma" in sym["a.py"]
    assert "-legacy" in sym["a.py"]
    assert "~alpha" in sym["a.py"]
    assert "beta" not in sym["a.py"]          # untouched symbol stays out
    assert "+helper" in sym["web.ts"]
    assert "(1 file not analyzed: data.csv)" in out


def test_pr_unknown_base_errors(pr_repo, monkeypatch, capsys):
    monkeypatch.chdir(pr_repo)
    code, out, err = run(["pr", "no-such-branch"], capsys)
    assert code == 2
    assert "unknown base revision" in err


def test_pr_budget_drops_symbols_then_rows(pr_repo, monkeypatch, capsys):
    monkeypatch.chdir(pr_repo)
    full_out = ok(["pr", "main"], capsys)
    budget = gitbrief._est(full_out.splitlines()) - 3
    out = ok(["pr", "main", "--max-tokens", str(budget)], capsys)
    assert gitbrief._est(out.splitlines()) <= budget
    assert "changed symbols (heuristic" not in out  # dropped first
    assert "diffstat (3 files," in out
    # The floor is constant-size; the drop announcement is its price.
    tiny = ok(["pr", "main", "--max-tokens", "50"], capsys)
    assert gitbrief._est(tiny.splitlines()) <= 50
    assert "dropped for --max-tokens 50" in tiny
    assert "diffstat (3 files," in tiny          # totals never dropped
    assert "commits (3):" in tiny                # counts never dropped


# --------------------------------------------------------------- read-only

def test_every_mode_is_read_only(repo, pr_repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    before = snapshot(repo)
    for argv in ([], ["hunks"], ["show", "b.txt"], ["log", "-n", "3"]):
        ok(argv, capsys)
        assert snapshot(repo) == before, "mode %r mutated state" % argv
    monkeypatch.chdir(pr_repo)
    before = snapshot(pr_repo)
    ok(["pr", "main"], capsys)
    assert snapshot(pr_repo) == before


# ------------------------------------------------------------ determinism

def test_output_is_deterministic(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    assert ok([], capsys) == ok([], capsys)
    assert ok(["hunks"], capsys) == ok(["hunks"], capsys)


def test_outside_repo_errors(tmp_path, monkeypatch, capsys):
    plain = tmp_path / "plain"
    plain.mkdir()
    monkeypatch.chdir(plain)
    # The host's home dir may itself be a git repo (it is on this machine);
    # a ceiling keeps git from walking up and "finding" it, which would
    # turn this test into a multi-minute status scan of the whole home tree.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    code, out, err = run([], capsys)
    assert code == 2
    assert "git" in err


# ------------------------------------------- default token cap (ADR-006)

def test_default_max_tokens_is_on():
    assert gitbrief.DEFAULT_MAX_TOKENS > 0


def test_default_budget_caps_a_large_hunks_view(repo, monkeypatch, capsys):
    """`hunks` on a big working diff is exactly the call that floods a
    context window, and never the call anyone thinks to guard."""
    monkeypatch.chdir(repo)
    big = repo / "big_change.py"
    big.write_text("\n".join("added_%d = %d  # padding padding padding" % (i, i)
                             for i in range(3000)), encoding="utf-8")
    g(repo, "add", "big_change.py")
    out = ok(["hunks"], capsys)
    assert gitbrief._est(out.splitlines()) <= gitbrief.DEFAULT_MAX_TOKENS


def test_max_tokens_zero_restores_unbounded_output(repo, monkeypatch, capsys):
    big = repo / "big_change.py"
    big.write_text("\n".join("added_%d = %d  # padding padding padding" % (i, i)
                             for i in range(3000)), encoding="utf-8")
    g(repo, "add", "big_change.py")
    monkeypatch.chdir(repo)
    capped = ok(["hunks"], capsys)
    unbounded = ok(["hunks", "--max-tokens", "0"], capsys)
    assert len(unbounded) > len(capped)


def test_small_diff_is_untouched_by_the_default(repo, monkeypatch, capsys):
    """The default must be invisible for ordinary calls."""
    monkeypatch.chdir(repo)
    deflt = ok([], capsys)
    unbounded = ok(["--max-tokens", "0"], capsys)
    assert deflt == unbounded


# ------------------------------------------------- git discovery ceiling

def test_git_env_sets_a_ceiling_at_home(monkeypatch):
    """Without a ceiling, a run outside any project climbs to $HOME; on a
    machine whose home is itself a repo, that silently adopts it and scans
    the whole home tree -- a multi-minute hang that looks like work."""
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    monkeypatch.delenv("GITBRIEF_NO_CEILING", raising=False)
    env = gitbrief._git_env()
    assert env["GIT_CEILING_DIRECTORIES"] == os.path.expanduser("~")


def test_git_env_respects_a_user_set_ceiling(monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", "/somewhere/else")
    monkeypatch.delenv("GITBRIEF_NO_CEILING", raising=False)
    assert gitbrief._git_env()["GIT_CEILING_DIRECTORIES"] == "/somewhere/else"


def test_git_env_escape_hatch_disables_the_ceiling(monkeypatch):
    """The one repo the ceiling excludes is a repo located exactly at
    $HOME (a dotfiles checkout); this is how you point the tool at it."""
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    monkeypatch.setenv("GITBRIEF_NO_CEILING", "1")
    assert "GIT_CEILING_DIRECTORIES" not in gitbrief._git_env()


def test_repo_below_the_ceiling_is_still_found(repo, monkeypatch):
    """The ceiling stops the walk at $HOME; everything under it must still
    resolve normally from a subdirectory."""
    sub = repo / "nested" / "deeper"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    root = gitbrief._git("rev-parse", "--show-toplevel").strip()
    assert os.path.realpath(root) == os.path.realpath(str(repo))


# ------------------------------------------------ v0.3.0 review fixes

def test_default_counts_are_right_from_a_subdirectory(tmp_path, monkeypatch,
                                                     capsys):
    """Porcelain v2 status honours status.relativePaths (cwd-relative),
    diff --numstat does not (root-relative), so from a subdirectory every
    lookup missed and every count read +0 -0."""
    work = tmp_path / "sub"
    work.mkdir()
    g(work, "init", "-b", "main")
    from conftest import commit_file, write
    commit_file(work, "pkg/mod.py", "a = 1\n", "init")
    commit_file(work, "top.txt", "t\n", "top")
    write(work, "pkg/mod.py", "a = 1\nb = 2\n")        # unstaged +1 -0
    write(work, "top.txt", "t\nu\nv\n")                 # unstaged +2 -0
    write(work, "pkg/new.txt", "n1\nn2\n")              # untracked +2
    monkeypatch.chdir(work / "pkg")
    out = ok([], capsys)
    lines = [" ".join(l.split()) for l in out.splitlines()]
    assert "unstaged (2 files, +3 -0):" in out
    assert "M pkg/mod.py +1 -0" in lines
    assert "M top.txt +2 -0" in lines
    assert "? pkg/new.txt +2 -0" in lines
    code, _, err = run(["show", "new.txt"], capsys)    # cwd-relative name
    assert code == 2 and "untracked" in err


def test_user_diff_config_does_not_reshape_parsed_diffs(repo, monkeypatch,
                                                        capsys):
    """diff.noprefix chopped two characters off every `hunks` path, and an
    external diff driver replaced the patch text entirely."""
    monkeypatch.chdir(repo)
    want = ok(["hunks"], capsys)
    g(repo, "config", "diff.noprefix", "true")
    assert ok(["hunks"], capsys) == want
    g(repo, "config", "diff.noprefix", "false")
    g(repo, "config", "diff.mnemonicPrefix", "true")
    assert ok(["hunks"], capsys) == want
    g(repo, "config", "diff.external", "echo EXTERNAL")
    assert ok(["hunks"], capsys) == want
    assert "EXTERNAL" not in ok(["show", "b.txt"], capsys)


def test_hunks_floor_is_bounded_for_a_wide_diff(tmp_path, monkeypatch,
                                                capsys):
    """Per-file counts are O(files); the last rung now keeps the head of
    the list and totals the rest, so a huge diff still fits the budget."""
    work = tmp_path / "wide"
    work.mkdir()
    g(work, "init", "-b", "main")
    from conftest import write
    for i in range(300):
        write(work, "f%03d.txt" % i, "x\n")
    g(work, "add", ".")
    g(work, "commit", "-m", "many")
    for i in range(300):
        write(work, "f%03d.txt" % i, "y\n")
    monkeypatch.chdir(work)
    out = ok(["hunks", "--max-tokens", "150"], capsys)
    lines = out.splitlines()
    assert gitbrief._est(lines) <= 150
    assert lines[0].startswith("f000.txt (1 hunk, +1 -1)")
    shown = len(lines) - 1
    assert lines[-1] == ("(… %d more files, +%d -%d, for --max-tokens 150)"
                         % (300 - shown, 300 - shown, 300 - shown))


PY_COND_V1 = ("import sys\n\nif sys.platform == 'win32':\n"
              "    def helper():\n        return 1\n")
PY_COND_V2 = PY_COND_V1.replace("return 1", "return 2")


def test_pr_sees_conditional_and_bom_python_symbols(tmp_path, monkeypatch,
                                                     capsys):
    work = tmp_path / "prc"
    work.mkdir()
    g(work, "init", "-b", "main")
    from conftest import commit_file
    commit_file(work, "cond.py", PY_COND_V1, "base")
    commit_file(work, "bom.py", "\ufeffdef f():\n    return 1\n", "bom base")
    g(work, "switch", "-c", "feature")
    commit_file(work, "cond.py", PY_COND_V2, "change helper")
    commit_file(work, "bom.py", "\ufeffdef f():\n    return 2\n", "bom edit")
    monkeypatch.chdir(work)
    out = ok(["pr", "main"], capsys)
    lines = [" ".join(l.split()) for l in out.splitlines()]
    assert "cond.py ~helper" in lines
    assert "bom.py ~f" in lines


def test_pr_batched_reads_match_per_file_reads(pr_repo, monkeypatch):
    """The cat-file / chunked-diff batch must answer exactly what one
    `git show` and one `git diff` per file did."""
    monkeypatch.chdir(pr_repo)
    base = g(pr_repo, "merge-base", "main", "HEAD").strip()
    paths = ["a.py", "web.ts", "data.csv", "no-such-file.py"]
    specs = ["%s:%s" % (rev, p) for p in paths for rev in (base, "HEAD")]
    blobs = gitbrief._blobs(specs)
    for spec in specs:
        rev, path = spec.split(":", 1)
        assert blobs[spec] == gitbrief._blob(rev, path).replace("\r\n", "\n")
    ranges = gitbrief._changed_ranges_many(base, paths, chunk=2)
    for path in ("a.py", "web.ts", "data.csv"):
        assert ranges[path] == gitbrief._changed_ranges(base, path)
    assert "no-such-file.py" not in ranges


def test_ts_symbols_count_code_after_a_closing_template_backtick():
    """The line closing a multi-line template was skipped whole; its `{`
    never opened, and a nested function after it read as top-level."""
    src = ("export function first() {\n"
           "  const q = sql(`SELECT *\n"
           "    FROM t`).then((r) => {\n"
           "    return r;\n"
           "  });\n"
           "  function inner() { return q; }\n"
           "  return inner();\n"
           "}\n"
           "export function second() {\n"
           "  return 2;\n"
           "}\n")
    syms = gitbrief._ts_symbols(src)
    assert [(s["name"], s["start"], s["end"]) for s in syms] == [
        ("first", 1, 8), ("second", 9, 11)]


# ------------------------------------------------ v0.6.0 review fixes

from conftest import write  # noqa: E402


def _plain_repo(tmp_path):
    from conftest import commit_file
    work = tmp_path / "plain"
    work.mkdir()
    g(work, "init", "-b", "main")
    commit_file(work, "a.txt", "one\n", "base")
    return work


def test_hunks_reports_binary_and_header_only_changes(tmp_path, monkeypatch,
                                                      capsys):
    """These have no ---/+++ lines; the file was dropped and the whole
    diff reported "no changes"."""
    work = _plain_repo(tmp_path)
    (work / "logo.bin").write_bytes(b"\0\1\2")
    (work / "empty.txt").write_text("")
    g(work, "add", "logo.bin", "empty.txt")
    # Both: Windows (core.filemode=false) reads the mode from the index,
    # Linux from the file, and `hunks` diffs HEAD against the work tree.
    g(work, "update-index", "--chmod=+x", "a.txt")
    os.chmod(str(work / "a.txt"), 0o755)
    monkeypatch.chdir(work)
    out = ok(["hunks"], capsys)
    assert "no changes" not in out
    assert "logo.bin (new file, binary)" in out
    assert "empty.txt (new file, empty)" in out
    assert "a.txt (mode 100644 → 100755)" in out


def test_hunks_path_with_spaces_from_header(tmp_path, monkeypatch, capsys):
    work = _plain_repo(tmp_path)
    (work / "my file.txt").write_text("")
    g(work, "add", "my file.txt")
    monkeypatch.chdir(work)
    assert "my file.txt (new file, empty)" in ok(["hunks"], capsys)


def test_removed_line_starting_with_dashes_is_content(tmp_path, monkeypatch,
                                                      capsys):
    from conftest import commit_file
    work = _plain_repo(tmp_path)
    commit_file(work, "sql.txt", "-- comment\nselect 1;\n", "sql")
    write(work, "sql.txt", "select 1;\n")
    monkeypatch.chdir(work)
    out = ok(["hunks"], capsys)
    assert "sql.txt (1 hunk, +0 -1)" in out
    assert "  --- comment" in out


def test_show_commit_sha_shows_that_commit(tmp_path, monkeypatch, capsys):
    from conftest import commit_file
    work = _plain_repo(tmp_path)
    g(work, "checkout", "-b", "side")
    commit_file(work, "b.txt", "bee\n", "side change")
    sha = g(work, "rev-parse", "--short", "HEAD").strip()
    g(work, "checkout", "main")      # not reachable from HEAD
    monkeypatch.chdir(work)
    out = ok(["show", sha], capsys)
    assert out.splitlines()[0].startswith("commit %s side change" % sha)
    assert "b.txt (new file, 1 hunk, +1 -0)" in out
    assert "+bee" in out


def test_show_root_commit(tmp_path, monkeypatch, capsys):
    work = _plain_repo(tmp_path)
    monkeypatch.chdir(work)
    out = ok(["show", "HEAD"], capsys)
    assert "a.txt (new file, 1 hunk, +1 -0)" in out


def test_show_missing_path_is_an_error(tmp_path, monkeypatch, capsys):
    work = _plain_repo(tmp_path)
    monkeypatch.chdir(work)
    code, out, err = run(["show", "nosuchfile.py"], capsys)
    assert code == 2
    assert "no such file" in err and out == ""


def test_show_unchanged_tracked_file_still_says_no_changes(tmp_path,
                                                          monkeypatch,
                                                          capsys):
    work = _plain_repo(tmp_path)
    monkeypatch.chdir(work)
    assert ok(["show", "a.txt"], capsys).strip() == "no changes in a.txt"


def test_log_git_error_is_not_no_matching_commits(tmp_path, monkeypatch,
                                                  capsys):
    work = _plain_repo(tmp_path)
    monkeypatch.chdir(work)
    code, out, err = run(["log", "--author", "["], capsys)
    assert code == 2, out
    assert "no matching commits" not in out


def test_log_on_unborn_branch_still_says_no_commits(tmp_path, monkeypatch,
                                                    capsys):
    work = tmp_path / "unborn"
    work.mkdir()
    g(work, "init", "-b", "main")
    monkeypatch.chdir(work)
    assert ok(["log"], capsys).strip() == "no matching commits"


def test_pr_counts_commits_past_the_listing_cap(tmp_path, monkeypatch,
                                                capsys):
    work = _plain_repo(tmp_path)
    g(work, "checkout", "-b", "feature")
    for n in range(8):
        g(work, "commit", "--allow-empty", "-q", "-m", "c%d" % n)
    monkeypatch.setattr(gitbrief, "PR_LIST_LIMIT", 5)
    monkeypatch.chdir(work)
    out = ok(["pr", "main", "--max-tokens", "0"], capsys)
    assert "commits (8):" in out
    assert "(… 3 more)" in out


def test_default_view_announces_dropped_file_lists(repo, monkeypatch,
                                                   capsys):
    monkeypatch.chdir(repo)
    out = ok(["--max-tokens", "60"], capsys)
    assert "dropped for --max-tokens 60" in out


def test_hunks_keep_a_line_holding_a_form_feed_whole(tmp_path, monkeypatch,
                                                     capsys):
    from conftest import commit_file
    work = _plain_repo(tmp_path)
    commit_file(work, "ff.txt", "a\x0cb\n", "ff")
    write(work, "ff.txt", "a\x0cc\n")
    monkeypatch.chdir(work)
    out = ok(["hunks"], capsys)
    assert "  -a\x0cb" in out and "  +a\x0cc" in out


def test_max_tokens_before_a_subcommand_is_honoured(repo, monkeypatch,
                                                    capsys):
    # A subparser default used to overwrite the top-level value.
    monkeypatch.chdir(repo)
    before = ok(["--max-tokens", "1", "log", "-n", "5"], capsys)
    after = ok(["log", "--max-tokens", "1", "-n", "5"], capsys)
    assert "more commits elided" in before
    assert before == after
    assert ok(["--max-tokens", "1", "hunks"], capsys) == \
        ok(["hunks", "--max-tokens", "1"], capsys)
    # both given: the one after the subcommand wins
    assert ok(["--max-tokens", "1", "log", "--max-tokens", "0", "-n", "5"],
              capsys) == ok(["log", "-n", "5"], capsys)


def test_pr_budget_announces_what_it_dropped(pr_repo, monkeypatch, capsys):
    # The symbol section and file list used to vanish without a word.
    monkeypatch.chdir(pr_repo)
    full_out = ok(["pr", "main"], capsys)
    budget = gitbrief._est(full_out.splitlines()) - 3
    out = ok(["pr", "main", "--max-tokens", str(budget)], capsys)
    assert gitbrief._est(out.splitlines()) <= budget
    assert ("(changed symbols (2 files) dropped for --max-tokens %d)"
            % budget) in out
    lean = ok(["pr", "main", "--max-tokens", "60"], capsys)
    assert gitbrief._est(lean.splitlines()) <= 60
    assert "per-file list (3 files)" in lean
    assert "dropped for --max-tokens 60" in lean


def test_pr_wide_branch_announces_dropped_symbols_and_files(
        tmp_path, monkeypatch, capsys):
    # The original repro shape: every file gains a def, too many files
    # for the default budget to list.
    from conftest import write
    work = _plain_repo(tmp_path)
    for i in range(600):
        write(work, "pkg/mod_%03d.py" % i, "def f():\n    pass\n")
    g(work, "add", "-A")
    g(work, "commit", "-q", "-m", "base")
    g(work, "checkout", "-q", "-b", "feature")
    for i in range(600):
        write(work, "pkg/mod_%03d.py" % i,
              "def f():\n    return 1\n\n\ndef g():\n    pass\n")
    g(work, "commit", "-q", "-am", "touch all")
    monkeypatch.chdir(work)
    out = ok(["pr", "main"], capsys)
    assert gitbrief._est(out.splitlines()) <= gitbrief.DEFAULT_MAX_TOKENS
    assert "diffstat (600 files," in out
    assert ("(per-file list (600 files), changed symbols (600 files) "
            "dropped for --max-tokens %d)" % gitbrief.DEFAULT_MAX_TOKENS) in out


@pytest.mark.parametrize("spec", ["HEAD~1..HEAD", "HEAD..HEAD~1",
                                  "HEAD~1...HEAD", "HEAD^@"])
def test_show_range_is_named_as_a_range(tmp_path, monkeypatch, capsys,
                                        spec):
    # rev-parse --verify exits 1 for a range yet prints both ends; that
    # used to reach git log as one revision and fail with a cut-off error.
    from conftest import commit_file
    work = _plain_repo(tmp_path)
    commit_file(work, "b.txt", "bee\n", "second")
    monkeypatch.chdir(work)
    code, out, err = run(["show", spec], capsys)
    assert code == 2 and out == ""
    assert "is a range; show takes one commit, not a range" in err


def test_pr_range_base_is_named_as_a_range(pr_repo, monkeypatch, capsys):
    monkeypatch.chdir(pr_repo)
    code, out, err = run(["pr", "main..HEAD"], capsys)
    assert code == 2
    assert "is a range; pr takes one base revision" in err


# ------------------------------------------------------ wave-3 papercuts

def _crlf_repo(tmp_path):
    from conftest import commit_file
    work = _plain_repo(tmp_path)
    g(work, "config", "core.autocrlf", "false")
    commit_file(work, "u.txt", "héllo\nwörld\n", "lf")
    with open(os.path.join(str(work), "u.txt"), "w", encoding="utf-8",
              newline="") as fh:
        fh.write("héllo\r\nwörld\r\n")
    return work


def test_hunks_line_ending_only_change_is_visible(tmp_path, monkeypatch,
                                                  capsys):
    """Text mode dropped every CR, so LF → CRLF showed as - and + lines
    that were identical."""
    monkeypatch.chdir(_crlf_repo(tmp_path))
    out = ok(["hunks"], capsys)
    assert out.splitlines() == [
        "u.txt (line endings only: LF → CRLF, 1 hunk, +2 -2)",
        "  @@ -1,2 +1,2 @@",
        "  -héllo", "  -wörld", "  +héllo␍", "  +wörld␍"]
    show = ok(["show", "u.txt"], capsys).splitlines()
    assert show[0] == "(line endings only: LF → CRLF)"
    assert show[-2:] == ["+héllo␍", "+wörld␍"]


def test_hunks_crlf_file_edit_carries_no_cr_marks(tmp_path, monkeypatch,
                                                  capsys):
    """Both sides CRLF: the endings agree, so nothing is marked."""
    from conftest import commit_file
    work = _plain_repo(tmp_path)
    g(work, "config", "core.autocrlf", "false")
    path = os.path.join(str(work), "c.txt")
    for text, msg in (("a\r\nb\r\n", "crlf"), ("a\r\nB\r\n", None)):
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        if msg:
            g(work, "add", "c.txt")
            g(work, "commit", "-m", msg)
    monkeypatch.chdir(work)
    out = ok(["hunks"], capsys)
    assert "␍" not in out and "\r" not in out
    assert "  -b" in out and "  +B" in out


def test_hunks_nonexistent_path_is_an_error(tmp_path, monkeypatch, capsys):
    """"no changes in nope.txt" read as "that file is clean"."""
    work = _plain_repo(tmp_path)
    monkeypatch.chdir(work)
    code, out, err = run(["hunks", "nope.txt"], capsys)
    assert code == 2 and out == ""
    assert "nope.txt: no such file in the repo or working tree" in err
    with open("new.txt", "w") as fh:
        fh.write("n\n")
    code, out, err = run(["hunks", "new.txt"], capsys)
    assert code == 2 and "new.txt is untracked" in err
    assert ok(["hunks", "a.txt"], capsys).strip() == "no changes in a.txt"


def test_log_budget_keeps_the_largest_prefix(repo, monkeypatch, capsys):
    """Whole, half, then one commit: a 302-commit log fell to one line."""
    monkeypatch.chdir(repo)
    lines = ok(["log", "-n", "7", "--max-tokens", "0"], capsys).splitlines()
    tail = "(… 2 more commits elided for --max-tokens 9999)"
    budget = gitbrief._est(lines[:5] + [tail])
    out = ok(["log", "-n", "7", "--max-tokens", str(budget)], capsys)
    assert out.splitlines()[:5] == lines[:5]
    assert "(… 2 more commits elided" in out


def test_pr_budget_keeps_the_largest_commit_prefix():
    """A fixed 3-commit rung used 350 bytes of an 8000-byte budget."""
    def render(k, per_file, with_symbols):
        return ["x" * 39] * k        # 10 tokens a line
    assert gitbrief._largest_pr(100, render, 255) == 25
    assert gitbrief._largest_pr(100, render, 5) == 1
    assert gitbrief._largest_pr(0, render, 5) == 0


@pytest.mark.parametrize("value", ["0", "false", "off", "no", ""])
def test_ceiling_off_values_keep_the_ceiling(monkeypatch, value):
    """`=0` used to lift the ceiling: any non-empty string was truthy."""
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    monkeypatch.setenv("GITBRIEF_NO_CEILING", value)
    assert gitbrief._git_env()["GIT_CEILING_DIRECTORIES"] == \
        os.path.expanduser("~")


def test_ceiling_refusal_names_the_escape_hatch(tmp_path, monkeypatch,
                                                capsys):
    """A repo at $HOME is the one case the ceiling excludes; git's own
    "not a git repository" was false there and pointed nowhere."""
    home = tmp_path / "home"
    (home / "sub").mkdir(parents=True)
    g(home, "init", "-b", "main")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    monkeypatch.delenv("GITBRIEF_NO_CEILING", raising=False)
    monkeypatch.chdir(home / "sub")
    code, out, err = run(["log", "-n", "1"], capsys)
    assert code == 2
    assert "set GITBRIEF_NO_CEILING=1" in err


def test_output_is_lf_on_every_platform(monkeypatch, repo):
    """Windows' text-mode stdout wrote \r\n, one wasted token a line; a
    stdout opened with newline="\r\n" behaves the same way anywhere."""
    buf = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(
        buf, encoding="cp1252", newline="\r\n"))
    monkeypatch.chdir(repo)
    assert gitbrief.main([]) == 0
    sys.stdout.flush()
    assert buf.getvalue().count(b"\n") >= 2 and b"\r" not in buf.getvalue()


@pytest.mark.parametrize("header, path", [
    (r'diff --git "a/q\"x.py" "b/q\"x.py"', r'"q\"x.py"'),
    (r'diff --git "a/sp \t.py" "b/sp \t.py"', r'"sp \t.py"'),
])
def test_c_quoted_path_keeps_its_quotes(header, path):
    """A name git C-quotes printed as `/q\"x.py"`: the side prefix was cut
    without counting the opening quote. With no hunks it was dropped."""
    a, b = header[len("diff --git "):].split(' "b/')
    text = "\n".join([header, "--- " + a, '+++ "b/' + b,
                      "@@ -0,0 +1 @@", "+x", ""])
    assert [f["path"] for f in gitbrief.parse_diff(text)] == [path]
    empty = header + "\nnew file mode 100644\nindex 0000000..e69de29\n"
    assert [f["path"] for f in gitbrief.parse_diff(empty)] == [path]
