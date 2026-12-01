#!/usr/bin/env python3
"""issues.py -- token-lean issue/todo tracker for AI agent sessions.

Design goals:
  * One command per action. Agents never read or write the JSON directly.
  * Output is terse by default; full detail only on `show` / `next`.
  * Every issue is meant to carry enough context that a fresh session can
    implement it without asking the user anything.
  * One file per issue, so two branches touching different issues never
    conflict. IDs are random, so two branches filing new issues never
    collide on a filename either.

Store layout (discovered by walking up from cwd, like git):
    .issues/issues/k3f9-add-retry-to-fetcher.json    active work, one file each
    .issues/archived_issues.json                     retired work, one flat file
    .issues/.lock                                    transient write lock

Live issues are split per-file because they are edited constantly and by
parallel branches. The archive is a single file because it is append-mostly,
never scanned by day-to-day commands, and keeping it out of the live
directory is what keeps `ls` fast.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

STORE_DIRNAME = ".issues"
LIVE_SUBDIR = "issues"
ARCHIVE_FILE = "archived_issues.json"
LOCK_FILE = ".lock"
LEGACY_MARKER = "issues.json"  # a v1 store's live file; v2 has a directory

SCHEMA_VERSION = 2
STATUSES = ("open", "active", "blocked", "closed")
PRIORITIES = ("P0", "P1", "P2", "P3")
DEFAULT_PRIORITY = "P2"

# Crockford-ish base32: no 0/1/i/l/o/u, so ids can't be misread or misspoken.
# 30^4 = 810k -- collisions are checked against the store anyway.
ID_ALPHABET = "23456789abcdefghjkmnpqrstvwxyz"
ID_LEN = 4
SLUG_MAX = 48

LOCK_TIMEOUT_S = 10.0
LOCK_STALE_S = 120.0

# Token budget guards -- hard caps so a runaway store cannot flood a context.
LS_DEFAULT_LIMIT = 30
TITLE_COL = 44
BRIEF_CHARS = 200


# --------------------------------------------------------------------------
# plumbing
# --------------------------------------------------------------------------

def die(msg: str, code: int = 1):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def now() -> str:
    """Minute-precision local timestamp. Seconds are noise nobody reads."""
    return datetime.now().strftime("%Y-%m-%dT%H:%M")


def parse_ts(s: str) -> datetime:
    return datetime.strptime(s[:16], "%Y-%m-%dT%H:%M")


def find_store(explicit: str | None = None) -> Path:
    """--store flag > AI_ISSUES_DIR env > walk-up from cwd > script directory."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("AI_ISSUES_DIR")
    if env:
        return Path(env).expanduser().resolve()
    cur = Path.cwd().resolve()
    for d in (cur, *cur.parents):
        if (d / STORE_DIRNAME).is_dir():
            return d / STORE_DIRNAME
    return Path(__file__).resolve().parent / STORE_DIRNAME


class Lock:
    """Exclusive-create lockfile. Works on exFAT/NTFS/network shares alike."""

    def __init__(self, path: Path):
        self.path = path
        self.fd: int | None = None

    def __enter__(self) -> "Lock":
        deadline = time.time() + LOCK_TIMEOUT_S
        while True:
            try:
                self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode())
                return self
            except FileExistsError:
                if self._clear_if_stale():
                    continue
                if time.time() > deadline:
                    die(f"lock busy, another session is writing: {self.path}")
                time.sleep(0.05)

    def _clear_if_stale(self) -> bool:
        try:
            if time.time() - self.path.stat().st_mtime > LOCK_STALE_S:
                self.path.unlink()
                return True
        except OSError:
            pass
        return False

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
        try:
            self.path.unlink()
        except OSError:
            pass
        return False


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(f"corrupt issue file {path.name}: {e}")


def write_json(path: Path, data: dict):
    """Atomic replace so a crash mid-write cannot truncate a file.

    The temp name ends in .tmp, not .json, so a partial write is never
    picked up by the *.json directory scans.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------
# identity
# --------------------------------------------------------------------------

def slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:SLUG_MAX].rstrip("-") or "issue"


def filename(issue: dict) -> str:
    return f"{issue['id']}-{slugify(issue['title'])}.json"


def norm_id(raw: str) -> str:
    return raw.strip().lstrip("#").lower()


def gen_id(taken: set[str]) -> str:
    while True:
        s = "".join(secrets.choice(ID_ALPHABET) for _ in range(ID_LEN))
        if s not in taken:
            return s


# --------------------------------------------------------------------------
# store
# --------------------------------------------------------------------------

class Store:
    """One file per issue. Reads scan a directory; writes touch one file."""

    def __init__(self, root: Path, write: bool = False):
        self.root = root
        self.write = write
        self.lock: Lock | None = None

    @property
    def live_dir(self) -> Path:
        return self.root / LIVE_SUBDIR

    @property
    def arc_path(self) -> Path:
        return self.root / ARCHIVE_FILE

    def __enter__(self) -> "Store":
        if (self.root / LEGACY_MARKER).exists() and not self.live_dir.exists():
            die(f"store at {self.root} uses the old single-file format; "
                f"run: issues.py migrate")
        if self.write:
            self.live_dir.mkdir(parents=True, exist_ok=True)
            self.lock = Lock(self.root / LOCK_FILE).__enter__()
        return self

    def __exit__(self, *exc):
        if self.lock:
            self.lock.__exit__(*exc)
        return False

    # -- live reads -------------------------------------------------------
    def paths(self) -> list[Path]:
        d = self.live_dir
        return sorted(d.glob("*.json")) if d.is_dir() else []

    def load_all(self) -> list[dict]:
        return [read_json(p) for p in self.paths()]

    def find_path(self, iid: str) -> Path | None:
        if not self.live_dir.is_dir():
            return None
        return next(iter(sorted(self.live_dir.glob(f"{iid}-*.json"))), None)

    # -- archive reads ----------------------------------------------------
    def load_archive(self) -> dict:
        if not self.arc_path.exists():
            return {"version": SCHEMA_VERSION, "issues": []}
        db = read_json(self.arc_path)
        db.setdefault("issues", [])
        return db

    def archived_issues(self) -> list[dict]:
        return self.load_archive()["issues"]

    # -- lookup -----------------------------------------------------------
    def get(self, iid: str, archived_ok: bool = False) -> tuple[dict, Path | None, bool]:
        """Returns (issue, live_path_or_None, is_archived)."""
        p = self.find_path(iid)
        if p:
            return read_json(p), p, False
        if archived_ok:
            for i in self.archived_issues():
                if i["id"] == iid:
                    return i, None, True
        die(f"no issue #{iid}")

    def taken_ids(self) -> set[str]:
        live = {p.name.split("-", 1)[0] for p in self.paths()}
        return live | {i["id"] for i in self.archived_issues()}

    # -- writes -----------------------------------------------------------
    def save(self, issue: dict, old_path: Path | None = None) -> Path:
        """Write a live issue, renaming its file if the title changed."""
        new_path = self.live_dir / filename(issue)
        write_json(new_path, issue)
        if old_path and old_path.resolve() != new_path.resolve():
            old_path.unlink(missing_ok=True)
        return new_path

    def save_archive(self, db: dict):
        db["version"] = SCHEMA_VERSION
        write_json(self.arc_path, db)


# --------------------------------------------------------------------------
# model
# --------------------------------------------------------------------------

def new_issue(iid: str, title: str) -> dict:
    ts = now()
    return {
        "id": iid,
        "title": title,
        "status": "open",
        "priority": DEFAULT_PRIORITY,
        "tags": [],
        "description": "",
        "notes": "",
        "acceptance": [],
        "refs": [],
        "blocked_by": [],
        "created": ts,
        "updated": ts,
        "closed": None,
        "log": [],
    }


def resolve_blockers(issue: dict, live: dict[str, dict]) -> list[str]:
    """Blocker ids that are still open. Missing ids count as done (archived)."""
    out = []
    for b in issue.get("blocked_by", []):
        other = live.get(b)
        if other is not None and other["status"] != "closed":
            out.append(b)
    return out


def read_value(v: str) -> str:
    """'@path' loads the value from a file -- avoids shell-quoting long prose."""
    if v.startswith("@") and len(v) > 1:
        p = Path(v[1:]).expanduser()
        if not p.is_file():
            die(f"no such file: {p}")
        # utf-8-sig: PowerShell's redirects write a BOM that would otherwise
        # end up as a stray character at the head of the value.
        return p.read_text(encoding="utf-8-sig").strip()
    return v


def parse_ref(v: str) -> dict:
    """'PATH' or 'PATH=note'."""
    path, _, note = v.partition("=")
    ref = {"path": path.strip()}
    if note.strip():
        ref["note"] = note.strip()
    return ref


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------

def trunc(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "~"


def row(issue: dict, blockers: list[str]) -> str:
    extra = []
    if issue["tags"]:
        extra.append("[" + ",".join(issue["tags"]) + "]")
    if blockers:
        extra.append("blk:" + ",".join(f"#{b}" for b in blockers))
    if issue["log"]:
        extra.append(f"log:{len(issue['log'])}")
    return (
        f"#{issue['id']:<6}{issue['priority']} {issue['status']:<8}"
        f"{trunc(issue['title'], TITLE_COL):<{TITLE_COL}} {' '.join(extra)}".rstrip()
    )


# Markdown grouping, first match wins. "Gated" is the useful one: open work that
# cannot start yet is what a plain status column fails to distinguish.
MD_SECTIONS = (
    ("Actionable", lambda i, blk: i["status"] in ("open", "active") and not blk),
    ("Gated", lambda i, blk: i["status"] in ("open", "active") and bool(blk)),
    ("Blocked", lambda i, blk: i["status"] == "blocked"),
    ("Closed", lambda i, blk: i["status"] == "closed"),
)


def md_escape(s: str) -> str:
    """Cell-safe: a bare pipe would split the column, a backslash would eat a char."""
    return s.replace("\\", "\\\\").replace("|", "\\|")


def md_table(items: list[dict], blocked_map: dict[str, list[str]]) -> list[str]:
    """One markdown table. A column appears only if some row would fill it."""
    show_status = len({i["status"] for i in items}) > 1
    show_tags = any(i["tags"] for i in items)
    show_blk = any(blocked_map[i["id"]] for i in items)

    head = ["ID", "P"]
    if show_status:
        head.append("Status")
    head.append("Title")
    if show_tags:
        head.append("Tags")
    if show_blk:
        head.append("Blocked by")

    L = [
        "| " + " | ".join(head) + " |",
        "|" + "|".join("---" for _ in head) + "|",
    ]
    for i in items:
        cells = [f"`{i['id']}`", i["priority"]]
        if show_status:
            cells.append(i["status"])
        cells.append(md_escape(i["title"]))
        if show_tags:
            cells.append(", ".join(i["tags"]))
        if show_blk:
            cells.append(" ".join(f"`{b}`" for b in blocked_map[i["id"]]))
        L.append("| " + " | ".join(cells) + " |")
    return L


def render_markdown(items: list[dict], blocked_map: dict[str, list[str]]) -> str:
    """Grouped markdown. Headings are dropped when everything lands in one bucket,
    so `ls --actionable --md` is a bare table rather than a table under one heading."""
    buckets: dict[str, list[dict]] = {}
    for i in items:
        for name, pred in MD_SECTIONS:
            if pred(i, blocked_map[i["id"]]):
                buckets.setdefault(name, []).append(i)
                break

    multi = len(buckets) > 1
    L = []
    for name, _ in MD_SECTIONS:
        rows = buckets.get(name)
        if not rows:
            continue
        if multi:
            L += [f"### {name} ({len(rows)})", ""]
        L += md_table(rows, blocked_map)
        if multi:
            L.append("")
    return "\n".join(L).rstrip()


def render_detail(issue: dict, archived: bool, blockers: list[str]) -> str:
    L = [f"#{issue['id']} {issue['title']}"]
    head = f"{issue['status']} {issue['priority']}"
    if issue["tags"]:
        head += "  tags:" + ",".join(issue["tags"])
    if issue.get("blocked_by"):
        open_set = set(blockers)
        head += "  blocked_by:" + ",".join(
            f"#{b}" + ("" if b in open_set else "(done)") for b in issue["blocked_by"]
        )
    head += f"  created:{issue['created']} updated:{issue['updated']}"
    if issue.get("closed"):
        head += f" closed:{issue['closed']}"
    if archived:
        head += "  [ARCHIVED]"
    L.append(head)

    if issue["description"]:
        L += ["", "DESC", issue["description"]]
    if issue["notes"]:
        L += ["", "NOTES", issue["notes"]]
    if issue["acceptance"]:
        L += ["", "ACCEPT"] + [f"- {a}" for a in issue["acceptance"]]
    if issue["refs"]:
        L += ["", "REFS"] + [
            f"- {r['path']}" + (f"  -- {r['note']}" if r.get("note") else "")
            for r in issue["refs"]
        ]
    if issue["log"]:
        L += ["", "LOG"] + [
            f"{e['ts']} [{e['status']}] {e['text']}" for e in issue["log"]
        ]
    return "\n".join(L)


def render_brief(issue: dict) -> str:
    L = [f"#{issue['id']} {issue['title']} ({issue['status']} {issue['priority']})"]
    if issue["description"]:
        L.append(trunc(issue["description"], BRIEF_CHARS))
    if issue["log"]:
        last = issue["log"][-1]
        L.append(f"last: {last['ts']} {trunc(last['text'], BRIEF_CHARS)}")
    return "\n".join(L)


def emit_json(obj):
    print(json.dumps(obj, indent=1, ensure_ascii=False))


def sort_key(issue: dict):
    """Priority first, then newest -- ids no longer carry an ordering."""
    return (issue["priority"], -_epoch(issue["created"]), issue["id"])


def _epoch(ts: str) -> float:
    try:
        return parse_ts(ts).timestamp()
    except ValueError:
        return 0.0


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def apply_fields(issue: dict, a, creating: bool):
    """Shared field application for `new` and `set`."""
    if getattr(a, "title", None) and not creating:
        issue["title"] = a.title
    if a.desc is not None:
        issue["description"] = read_value(a.desc)
    if a.notes is not None:
        issue["notes"] = read_value(a.notes)
    if a.priority:
        issue["priority"] = a.priority
    if a.status:
        issue["status"] = a.status
        issue["closed"] = now() if a.status == "closed" else None

    if getattr(a, "clear_accept", False):
        issue["acceptance"] = []
    for v in a.accept or []:
        issue["acceptance"].append(read_value(v))

    if getattr(a, "clear_refs", False):
        issue["refs"] = []
    for v in a.ref or []:
        issue["refs"].append(parse_ref(v))

    if getattr(a, "clear_tags", False):
        issue["tags"] = []
    for v in a.tag or []:
        for t in v.split(","):
            if t.strip() and t.strip() not in issue["tags"]:
                issue["tags"].append(t.strip())

    if getattr(a, "clear_blockers", False):
        issue["blocked_by"] = []
    for v in a.blocked_by or []:
        for b in str(v).split(","):
            b = norm_id(b)
            if b and b not in issue["blocked_by"]:
                if b == issue["id"]:
                    die("an issue cannot block itself")
                issue["blocked_by"].append(b)

    issue["updated"] = now()


def cmd_init(a, root: Path):
    (root / LIVE_SUBDIR).mkdir(parents=True, exist_ok=True)
    arc = root / ARCHIVE_FILE
    if not arc.exists():
        write_json(arc, {"version": SCHEMA_VERSION, "issues": []})
    print(f"store ready: {root}")


def cmd_new(a, root: Path):
    with Store(root, write=True) as s:
        iid = gen_id(s.taken_ids())
        issue = new_issue(iid, a.title)
        apply_fields(issue, a, creating=True)
        s.save(issue)
    print(f"#{iid} created")


def cmd_set(a, root: Path):
    with Store(root, write=True) as s:
        issue, path, _ = s.get(a.id)
        apply_fields(issue, a, creating=False)
        s.save(issue, old_path=path)
    print(f"#{a.id} updated")


def cmd_log(a, root: Path):
    with Store(root, write=True) as s:
        issue, path, _ = s.get(a.id)
        if a.status:
            issue["status"] = a.status
            issue["closed"] = now() if a.status == "closed" else None
        issue["log"].append(
            {"ts": now(), "status": issue["status"], "text": read_value(a.text)}
        )
        issue["updated"] = now()
        s.save(issue, old_path=path)
        st = issue["status"]
    print(f"#{a.id} {st} +log")


def cmd_status_shortcut(a, root: Path, status: str):
    with Store(root, write=True) as s:
        issue, path, _ = s.get(a.id)
        issue["status"] = status
        issue["closed"] = now() if status == "closed" else None
        if getattr(a, "text", None):
            issue["log"].append(
                {"ts": now(), "status": status, "text": read_value(a.text)}
            )
        issue["updated"] = now()
        s.save(issue, old_path=path)
    print(f"#{a.id} -> {status}")


def cmd_ls(a, root: Path):
    with Store(root) as s:
        items = s.archived_issues() if a.archived else s.load_all()
        live = {i["id"]: i for i in (s.load_all() if a.archived else items)}

        if a.status:
            want = set(a.status.split(","))
            items = [i for i in items if i["status"] in want]
        elif not (a.all or a.archived):
            items = [i for i in items if i["status"] != "closed"]
        if a.tag:
            want = set(a.tag.split(","))
            items = [i for i in items if want & set(i["tags"])]
        if a.priority:
            want = set(a.priority.split(","))
            items = [i for i in items if i["priority"] in want]

        blocked_map = {i["id"]: resolve_blockers(i, live) for i in items}
        if a.actionable:
            items = [
                i
                for i in items
                if i["status"] in ("open", "active") and not blocked_map[i["id"]]
            ]

        items.sort(key=sort_key)

        if a.json:
            emit_json(items[: a.limit])
            return
        if not items:
            print("(none)")
            return

        shown = items[: a.limit]
        if a.md:
            print(render_markdown(shown, blocked_map))
            if len(items) > len(shown):
                print(f"\n_+{len(items) - len(shown)} more (--limit N)_")
            return

        for i in shown:
            print(row(i, blocked_map[i["id"]]))
        if len(items) > len(shown):
            print(f"... +{len(items) - len(shown)} more (--limit N)")


def cmd_show(a, root: Path):
    with Store(root) as s:
        out = []
        need_blockers = False
        for iid in a.id:
            issue, _, archived = s.get(iid, archived_ok=True)
            need_blockers |= bool(issue.get("blocked_by"))
            out.append((issue, archived))
        live = {i["id"]: i for i in s.load_all()} if need_blockers else {}

        if a.json:
            emit_json([o[0] for o in out])
            return
        chunks = [
            render_brief(i) if a.brief else render_detail(i, arc, resolve_blockers(i, live))
            for i, arc in out
        ]
        print("\n\n".join(chunks))


def cmd_next(a, root: Path):
    with Store(root) as s:
        all_live = s.load_all()
        live = {i["id"]: i for i in all_live}
        pool = [
            i
            for i in all_live
            if i["status"] in ("open", "active") and not resolve_blockers(i, live)
        ]
        if not pool:
            print("(nothing actionable)")
            return
        # active work first -- finish what a prior session started.
        pool.sort(key=lambda i: (i["status"] != "active",) + sort_key(i))
        pick = pool[0]
        if a.json:
            emit_json(pick)
            return
        print(render_detail(pick, False, []))
        if len(pool) > 1:
            print(f"\n({len(pool) - 1} other actionable: "
                  + " ".join(f"#{i['id']}" for i in pool[1:8]) + ")")


def cmd_archive(a, root: Path):
    """Move live issue files into the flat archive, deleting their files."""
    with Store(root, write=True) as s:
        targets: list[tuple[dict, Path]] = []
        if a.days is not None:
            cutoff = datetime.now() - timedelta(days=a.days)
            for p in s.paths():
                i = read_json(p)
                if i["status"] == "closed" and i.get("closed") \
                        and parse_ts(i["closed"]) < cutoff:
                    targets.append((i, p))
        else:
            if not a.id:
                die("give issue ids or --days N")
            for iid in a.id:
                issue, path, _ = s.get(iid)
                if issue["status"] != "closed" and not a.force:
                    die(f"#{iid} is {issue['status']}, not closed (use --force)")
                targets.append((issue, path))

        if targets:
            db = s.load_archive()
            for issue, _ in targets:
                issue["archived"] = now()
                db["issues"].append(issue)
            # Archive is written first: a crash between the two steps leaves a
            # duplicate, which is recoverable. The reverse would lose the issue.
            s.save_archive(db)
            for _, path in targets:
                path.unlink(missing_ok=True)
        moved = [i["id"] for i, _ in targets]
    print(f"archived: {' '.join('#' + m for m in moved) or '(none)'}")


def cmd_unarchive(a, root: Path):
    with Store(root, write=True) as s:
        db = s.load_archive()
        by_id = {i["id"]: i for i in db["issues"]}
        restored = []
        for iid in a.id:
            issue = by_id.get(iid)
            if not issue:
                die(f"#{iid} not in archive")
            issue.pop("archived", None)
            issue["updated"] = now()
            s.save(issue)
            db["issues"].remove(issue)
            restored.append(iid)
        s.save_archive(db)
    print(f"restored: {' '.join('#' + m for m in restored)}")


def cmd_rm(a, root: Path):
    if not a.yes:
        die("destructive; re-run with --yes (prefer `archive`, which is reversible)")
    with Store(root, write=True) as s:
        db = s.load_archive()
        arc_dirty = False
        for iid in a.id:
            issue, path, archived = s.get(iid, archived_ok=True)
            if archived:
                db["issues"] = [i for i in db["issues"] if i["id"] != iid]
                arc_dirty = True
            else:
                path.unlink()
        if arc_dirty:
            s.save_archive(db)
    print(f"deleted: {' '.join('#' + i for i in a.id)}")


def cmd_stats(a, root: Path):
    with Store(root) as s:
        all_live = s.load_all()
        live = {i["id"]: i for i in all_live}
        counts = {k: 0 for k in STATUSES}
        for i in all_live:
            counts[i["status"]] = counts.get(i["status"], 0) + 1
        gated = sum(
            1
            for i in all_live
            if i["status"] in ("open", "active") and resolve_blockers(i, live)
        )
        n_arc = len(s.archived_issues())
        if a.json:
            emit_json({**counts, "gated": gated, "archived": n_arc, "store": str(root)})
            return
        print(
            "  ".join(f"{k} {counts[k]}" for k in STATUSES)
            + f"  gated {gated}  archived {n_arc}"
        )
        print(f"store: {root}")


def cmd_migrate(a, root: Path):
    """Convert a v1 single-file store into the one-file-per-issue layout."""
    old_live = root / LEGACY_MARKER
    old_arc = root / ARCHIVE_FILE
    if not old_live.exists():
        die(f"nothing to migrate: {old_live} not found")

    remap: dict[str, str] = {}
    taken: set[str] = set()
    batches = []
    for src, archived in ((old_live, False), (old_arc, True)):
        issues = read_json(src)["issues"] if src.exists() else []
        for i in issues:
            new = gen_id(taken)
            taken.add(new)
            remap[str(i["id"])] = new
        batches.append((issues, archived))

    # Deliberately not entering Store(): its guard rejects the very layout
    # this command exists to convert.
    (root / LIVE_SUBDIR).mkdir(parents=True, exist_ok=True)
    s = Store(root)
    with Lock(root / LOCK_FILE):
        # Back up the originals first: the archive is rewritten in place.
        for f in (old_live, old_arc):
            if f.exists():
                f.replace(f.with_name(f.name + ".bak"))
        for issues, archived in batches:
            for i in issues:
                i["id"] = remap[str(i["id"])]
                i["blocked_by"] = [
                    remap[str(b)] for b in i.get("blocked_by", []) if str(b) in remap
                ]
        s.save_archive({"version": SCHEMA_VERSION, "issues": batches[1][0]})
        for i in batches[0][0]:
            write_json(s.live_dir / filename(i), i)

    print(f"migrated {len(remap)} issues; old files kept as *.bak")
    for old, new in remap.items():
        print(f"  #{old} -> #{new}")


# --------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------

def add_field_flags(p, creating: bool):
    p.add_argument("-d", "--desc", help="description ('@file' to load from file)")
    p.add_argument("-n", "--notes", help="implementation notes ('@file' works)")
    p.add_argument("-a", "--accept", action="append", help="acceptance criterion (repeatable)")
    p.add_argument("-r", "--ref", action="append",
                   help="external path, 'PATH' or 'PATH=note' (repeatable)")
    p.add_argument("-p", "--priority", choices=PRIORITIES)
    p.add_argument("-g", "--tag", action="append", help="tag, comma-separated ok (repeatable)")
    p.add_argument("-b", "--blocked-by", action="append", help="blocking issue id (repeatable)")
    p.add_argument("-s", "--status", choices=STATUSES)
    if not creating:
        p.add_argument("--title", help="rename (also renames the file)")
        p.add_argument("--clear-accept", action="store_true")
        p.add_argument("--clear-refs", action="store_true")
        p.add_argument("--clear-tags", action="store_true")
        p.add_argument("--clear-blockers", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="issues", description=__doc__.splitlines()[0])
    ap.add_argument("--store", help="override store dir (default: walk up for .issues/)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="create a .issues store in the current directory")
    sub.add_parser("migrate", help="convert an old single-file store to this layout")

    p = sub.add_parser("new", help="create an issue")
    p.add_argument("title")
    add_field_flags(p, creating=True)

    p = sub.add_parser("set", help="edit fields of an issue")
    p.add_argument("id", type=norm_id)
    add_field_flags(p, creating=False)

    p = sub.add_parser("log", help="append a status update (progress note)")
    p.add_argument("id", type=norm_id)
    p.add_argument("text", help="'@file' to load from file")
    p.add_argument("-s", "--status", choices=STATUSES, help="also change status")

    for name, status, helptext in (
        ("start", "active", "mark in progress"),
        ("block", "blocked", "mark blocked"),
        ("close", "closed", "mark done"),
        ("reopen", "open", "return to open"),
    ):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("id", type=norm_id)
        p.add_argument("text", nargs="?", help="optional log entry")
        p.set_defaults(_status=status)

    p = sub.add_parser("ls", help="list issues, one line each")
    p.add_argument("--status", help="comma list: open,active,blocked,closed")
    p.add_argument("--tag")
    p.add_argument("--priority")
    p.add_argument("--all", action="store_true", help="include closed")
    p.add_argument("--archived", action="store_true", help="list the archive instead")
    p.add_argument("--actionable", action="store_true", help="open/active with no open blockers")
    p.add_argument("--limit", type=int, default=LS_DEFAULT_LIMIT)
    p.add_argument("--json", action="store_true")
    p.add_argument("--md", action="store_true",
                   help="markdown tables, full titles, grouped actionable/gated/closed")

    p = sub.add_parser("show", help="full detail for one or more issues")
    p.add_argument("id", type=norm_id, nargs="+")
    p.add_argument("--brief", action="store_true", help="title + truncated desc + last log")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("next", help="the single best issue to work on right now")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("archive", help="move closed issues out of the main store")
    p.add_argument("id", type=norm_id, nargs="*")
    p.add_argument("--days", type=int, metavar="N",
                   help="sweep everything closed more than N days ago")
    p.add_argument("--force", action="store_true", help="archive even if not closed")

    p = sub.add_parser("unarchive", help="restore issues from the archive")
    p.add_argument("id", type=norm_id, nargs="+")

    p = sub.add_parser("rm", help="delete permanently (prefer archive)")
    p.add_argument("id", type=norm_id, nargs="+")
    p.add_argument("--yes", action="store_true")

    p = sub.add_parser("stats", help="counts by status")
    p.add_argument("--json", action="store_true")

    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    root = find_store(a.store)

    if a.cmd == "init":
        return cmd_init(a, root if a.store else Path.cwd() / STORE_DIRNAME)
    if a.cmd == "migrate":
        return cmd_migrate(a, root)

    if a.cmd in ("start", "block", "close", "reopen"):
        return cmd_status_shortcut(a, root, a._status)

    handlers = {
        "new": cmd_new,
        "set": cmd_set,
        "log": cmd_log,
        "ls": cmd_ls,
        "show": cmd_show,
        "next": cmd_next,
        "archive": cmd_archive,
        "unarchive": cmd_unarchive,
        "rm": cmd_rm,
        "stats": cmd_stats,
    }
    return handlers[a.cmd](a, root)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
