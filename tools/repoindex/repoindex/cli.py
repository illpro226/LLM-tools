"""repoindex CLI: build / update / status / sql over .repoindex/index.db."""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

from . import db as dbmod
from . import extract as extractmod
from . import resolve as resolvemod
from . import walk as walkmod

DB_RELPATH = os.path.join(".repoindex", "index.db")


def _db_path(root):
    return os.path.join(root, DB_RELPATH)


def ro_uri(db_path):
    """A read-only SQLite URI for db_path, percent-quoted. Unquoted, a `#`
    in the path (a `C#` project folder) started the URI fragment: the path
    was cut there, `?mode=ro` went with it, and the "read-only" `sql`
    created an empty database file beside the repo and reported "no such
    table"."""
    return "file:%s?mode=ro" % quote(db_path.replace(os.sep, "/"))


def _read(root, rel):
    # utf-8-sig: a byte-order mark is U+FEFF to ast.parse, so a BOM'd Python
    # file extracted as a syntax error — indexed with no symbols, silently.
    with open(os.path.join(root, rel), encoding="utf-8-sig",
              errors="replace") as f:
        return f.read()


def _hash(content):
    return hashlib.sha256(content.encode("utf-8", errors="replace")).hexdigest()


def _mtime(root, rel):
    return os.path.getmtime(os.path.join(root, rel))


def _run_repo_wide(conn, all_files, root):
    resolved = resolvemod.resolve_refs(all_files, root)
    dbmod.write_resolved_refs(conn, resolved)
    dbmod.write_go_implements(conn, resolvemod.go_structural_implements(all_files))
    dbmod.write_test_links(conn, resolvemod.seed_tests(all_files, root))


def _fail(msg):
    print(f"repoindex: {msg}", file=sys.stderr)
    return 2


def _unreadable(db_path, root, e):
    return (f"{os.path.relpath(db_path, root)}: unreadable index ({e}) "
            "-- run `repoindex build`")


_TMP_PREFIX = "index.db."
_TMP_SUFFIX = ".tmp"
_STALE_TMP_SECONDS = 3600


def _sweep_stale_tmps(index_dir):
    """Temp files a killed build left behind. Only old ones: a fresh one may
    belong to a build running right now in another process."""
    now = time.time()
    for name in os.listdir(index_dir):
        if name.startswith(_TMP_PREFIX) and _TMP_SUFFIX in name:
            p = os.path.join(index_dir, name)
            try:
                if now - os.path.getmtime(p) > _STALE_TMP_SECONDS:
                    os.remove(p)
            except OSError:
                pass


def _replace_with_retry(src, dst, attempts=20, delay=0.1):
    """os.replace is atomic, but on Windows it fails while another process
    has dst open (a reader mid-query, a concurrent build replacing it), so
    retry briefly before giving up."""
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(delay)


def build(root="."):
    """Build into a temp file beside the index, then os.replace it over the
    old one: a reader sees the old index or the new one, never a
    half-written one, and concurrent builds each replace a complete file."""
    root = os.path.abspath(root)
    index_dir = os.path.join(root, ".repoindex")
    os.makedirs(index_dir, exist_ok=True)
    db_path = _db_path(root)
    if os.path.isdir(db_path):
        return _fail(f"{os.path.relpath(db_path, root)} is a directory "
                     "-- remove it, then run `repoindex build`")
    _sweep_stale_tmps(index_dir)
    fd, tmp_path = tempfile.mkstemp(prefix=_TMP_PREFIX, suffix=_TMP_SUFFIX,
                                    dir=index_dir)
    os.close(fd)
    try:
        conn = dbmod.connect(tmp_path)
        try:
            dbmod.init_schema(conn)
            paths = walkmod.scan_repo(root)
            all_files = []
            for rel in paths:
                content = _read(root, rel)
                lang = extractmod.detect_language(rel, content)
                ef = extractmod.extract(rel, content, lang=lang)
                all_files.append(ef)
                dbmod.write_file_record(conn, rel, lang, _mtime(root, rel),
                                        _hash(content))
                dbmod.write_extracted(conn, ef)

            _run_repo_wide(conn, all_files, root)
            conn.commit()
        finally:
            conn.close()
        try:
            _replace_with_retry(tmp_path, db_path)
        except OSError as e:
            return _fail(f"could not replace {os.path.relpath(db_path, root)}"
                         f" ({e.strerror or e}) -- is another process "
                         "holding it? Re-run `repoindex build`")
    finally:
        for p in (tmp_path, tmp_path + "-journal"):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
    added = walkmod.ensure_gitignore_entry(root)

    n_symbols = sum(len(f.symbols) for f in all_files)
    print(f"repoindex: built {len(paths)} files, {n_symbols} symbols -> "
          f"{os.path.relpath(db_path, root)}")
    if added:
        print("repoindex: added .repoindex/ to .gitignore")
    _print_unparsed(sum(1 for f in all_files if f.parse_error))
    return 0


def update(root="."):
    root = os.path.abspath(root)
    db_path = _db_path(root)
    if not os.path.exists(db_path):
        return build(root)
    if os.path.isdir(db_path):
        return build(root)  # build reports it in one line

    try:
        conn = dbmod.connect(db_path)
    except sqlite3.DatabaseError as e:
        return _fail(_unreadable(db_path, root, e))
    try:
        return _update_db(conn, root)
    except sqlite3.DatabaseError as e:
        conn.close()
        if "locked" in str(e):
            return _fail(f"{os.path.relpath(db_path, root)} is locked by "
                         "another process -- retry `repoindex update`")
        # Corrupt, truncated or not a database: same as a missing index.
        print(f"repoindex: {_unreadable(db_path, root, e)} -- rebuilding",
              file=sys.stderr)
        return build(root)


def _update_db(conn, root):
    dbmod.init_schema(conn)

    known = {row[0]: (row[1], row[2], row[3]) for row in
              conn.execute("SELECT path, language, mtime, hash FROM files")}
    paths = set(walkmod.scan_repo(root))

    removed = set(known) - paths
    for rel in removed:
        dbmod.delete_file_rows(conn, rel)

    changed, unchanged = [], []
    for rel in sorted(paths):
        mtime = _mtime(root, rel)
        prior = known.get(rel)
        if prior is None:
            changed.append(rel)
            continue
        _prior_lang, prior_mtime, prior_hash = prior
        if mtime == prior_mtime:
            unchanged.append(rel)
            continue
        content = _read(root, rel)
        if _hash(content) == prior_hash:
            conn.execute("UPDATE files SET mtime = ? WHERE path = ?", (mtime, rel))
            unchanged.append(rel)
            continue
        changed.append(rel)

    all_files = [dbmod.load_extracted_from_db(conn, rel, known[rel][0])
                 for rel in unchanged]

    for rel in changed:
        content = _read(root, rel)
        lang = extractmod.detect_language(rel, content)
        ef = extractmod.extract(rel, content, lang=lang)
        dbmod.delete_file_rows(conn, rel)
        dbmod.write_file_record(conn, rel, lang, _mtime(root, rel), _hash(content))
        dbmod.write_extracted(conn, ef)
        all_files.append(ef)

    dbmod.clear_refs_and_derived(conn)
    _run_repo_wide(conn, all_files, root)
    conn.commit()
    n_unparsed = _count_parse_errors(conn)
    conn.close()

    print(f"repoindex: updated {len(changed)} changed, "
          f"{len(unchanged)} unchanged, {len(removed)} removed")
    _print_unparsed(n_unparsed)
    return 0


def _count_parse_errors(conn):
    """None for an index built before parse errors were recorded."""
    try:
        return conn.execute("SELECT COUNT(*) FROM parse_errors").fetchone()[0]
    except sqlite3.OperationalError:
        return None


def _print_unparsed(n, indent="repoindex: "):
    if n:
        print(f"{indent}{n} file(s) could not be parsed (indexed with no "
              "symbols) -- `repoindex sql \"select * from parse_errors\"`")


def status(root="."):
    root = os.path.abspath(root)
    db_path = _db_path(root)
    if not os.path.exists(db_path):
        print("repoindex: no index -- run `repoindex build`")
        return 1
    try:
        conn = sqlite3.connect(ro_uri(db_path), uri=True)
        try:
            return _status_report(conn, root)
        finally:
            conn.close()
    except sqlite3.DatabaseError as e:
        return _fail(_unreadable(db_path, root, e))


def _status_report(conn, root):
    known = {row[0]: (row[1], row[2]) for row in
              conn.execute("SELECT path, language, mtime FROM files")}
    paths = set(walkmod.scan_repo(root))

    stale = [rel for rel in paths & set(known)
             if _mtime(root, rel) != known[rel][1]]
    new_on_disk = paths - set(known)
    missing = set(known) - paths
    fresh = not stale and not new_on_disk and not missing

    lang_files, lang_symbols = {}, {}
    for lang, count in conn.execute(
            "SELECT language, COUNT(*) FROM files GROUP BY language"):
        lang_files[lang or "unknown"] = count
    for lang, count in conn.execute(
            "SELECT f.language, COUNT(*) FROM symbols s "
            "JOIN files f ON f.path = s.file GROUP BY f.language"):
        lang_symbols[lang or "unknown"] = count
    n_unparsed = _count_parse_errors(conn)

    print(f"repoindex status: {'fresh' if fresh else 'stale'}")
    _print_unparsed(n_unparsed, indent="  ")
    if n_unparsed is None:
        print("  index predates parse-error tracking -- run `repoindex build`")
    if stale:
        print(f"  {len(stale)} file(s) changed since last index")
    if new_on_disk:
        print(f"  {len(new_on_disk)} new file(s) not yet indexed")
    if missing:
        print(f"  {len(missing)} indexed file(s) no longer on disk")
    for lang in sorted(lang_files):
        print(f"  {lang}: {lang_files[lang]} files, "
              f"{lang_symbols.get(lang, 0)} symbols")
    return 0


_WRITE_RE = re.compile(
    r"^\s*(insert|update|delete|drop|alter|create|replace|attach|pragma|vacuum)\b",
    re.IGNORECASE)


def _index_readable(uri):
    """True if the index opens and has its `files` table."""
    try:
        conn = sqlite3.connect(uri, uri=True)
        try:
            return conn.execute("SELECT 1 FROM sqlite_master "
                                "WHERE name='files'").fetchone() is not None
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def sql(root, query):
    root = os.path.abspath(root)
    db_path = _db_path(root)
    if not os.path.exists(db_path):
        print("repoindex: no index -- run `repoindex build`", file=sys.stderr)
        return 1
    if _WRITE_RE.match(query):
        print("repoindex sql: read-only -- write statements are rejected",
              file=sys.stderr)
        return 2

    uri = ro_uri(db_path)
    try:
        conn = sqlite3.connect(uri, uri=True)
        cur = conn.execute(query)
        rows = cur.fetchall()
    except sqlite3.Error as e:
        if not _index_readable(uri):
            # Corrupt, truncated or emptied index: the bare sqlite error
            # ("file is not a database") reads like a bad query.
            e = _unreadable(db_path, root, e)
        print(f"repoindex sql: {e}", file=sys.stderr)
        return 2
    cols =[d[0] for d in cur.description] if cur.description else []
    _print_table(cols, rows)
    conn.close()
    return 0


def _print_table(cols, rows):
    if not cols:
        return
    # Cells are split into lines and measured per line: a multi-line value
    # (sqlite_master.sql) used to set its column's width to its whole length
    # and pad every line out to it. The last column is never padded.
    str_rows = [[("" if v is None else str(v)).splitlines() or [""]
                 for v in row] for row in rows]
    widths = [len(c) for c in cols]
    for row in str_rows:
        for i, cell in enumerate(row[:-1]):
            widths[i] = max([widths[i]] + [len(ln) for ln in cell])

    def fmt(vals):
        return "  ".join(v.ljust(widths[i]) for i, v in enumerate(vals)).rstrip()

    print(fmt(cols))
    print(fmt(["-" * w for w in widths[:-1]] + ["-" * len(cols[-1])]))
    for row in str_rows:
        for k in range(max(len(cell) for cell in row)):
            print(fmt([cell[k] if k < len(cell) else "" for cell in row]))


def _pin_utf8():
    """Paths and `sql` result rows are echoed verbatim; a cp1252 console
    default would replace anything non-ASCII with `?`."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _git_toplevel(cwd):
    """`git rev-parse --show-toplevel`, with the walk capped at $HOME like
    codediff/gitbrief: a dotfiles repo at $HOME would otherwise adopt every
    unrelated directory below it. GIT_CEILING_DIRECTORIES, if set, wins."""
    env = dict(os.environ)
    home = os.path.expanduser("~")
    if "GIT_CEILING_DIRECTORIES" not in env and home and os.path.isdir(home):
        env["GIT_CEILING_DIRECTORIES"] = home
    try:
        proc = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                              cwd=cwd, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    top = proc.stdout.strip()
    return os.path.abspath(top) if proc.returncode == 0 and top else None


def _nearest_index_dir(cwd):
    """The closest ancestor (below $HOME) that already has a .repoindex/."""
    home = os.path.normcase(os.path.abspath(os.path.expanduser("~")))
    d = os.path.abspath(cwd)
    while os.path.normcase(d) != home:
        if os.path.isdir(os.path.join(d, ".repoindex")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return None


def resolve_root(explicit):
    """(root, None) or (None, one-line error). An explicit --root must be an
    existing directory -- build never creates it. Without one, the git
    toplevel, else the nearest existing index: never the bare cwd, which
    from a subdirectory built a second, partial index and a stray
    .gitignore."""
    if explicit is not None:
        if not os.path.isdir(explicit):
            return None, f"--root {explicit}: not a directory"
        return os.path.abspath(explicit), None
    cwd = os.getcwd()
    root = _git_toplevel(cwd) or _nearest_index_dir(cwd)
    if root is None:
        return None, ("not inside a git repo or an indexed tree "
                      "-- pass --root DIR")
    return root, None


def main(argv=None):
    _pin_utf8()
    parser = argparse.ArgumentParser(prog="repoindex")
    parser.add_argument("--root", default=None,
                        help="repo root (default: the git toplevel, else the "
                             "nearest directory with a .repoindex/)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build")
    sub.add_parser("update")
    sub.add_parser("status")
    sql_parser = sub.add_parser("sql")
    sql_parser.add_argument("query")

    args = parser.parse_args(argv)
    root, err = resolve_root(args.root)
    if err:
        return _fail(err)
    if args.command == "build":
        return build(root)
    if args.command == "update":
        return update(root)
    if args.command == "status":
        return status(root)
    if args.command == "sql":
        return sql(root, args.query)
    return 1


if __name__ == "__main__":
    sys.exit(main())
