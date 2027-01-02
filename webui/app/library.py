"""The index of all pictures: SQLite, filled from the files themselves, so it can be deleted and made again.

(Only favourites, albums and the trash live here alone.) Searching and filtering happen in the browser, which gets the
whole index once and afterwards only what changed, by revision number.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from . import meta
from .config import Config

SUFFIXES = {".png", ".webp", ".jpg", ".jpeg"}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS images(
  id INTEGER PRIMARY KEY, uid TEXT UNIQUE NOT NULL, path TEXT UNIQUE NOT NULL, created REAL NOT NULL,
  mtime INTEGER NOT NULL, bytes INTEGER NOT NULL, w INTEGER NOT NULL, h INTEGER NOT NULL,
  prompt TEXT NOT NULL DEFAULT '', negative TEXT NOT NULL DEFAULT '', seed INTEGER, steps INTEGER, cfg REAL,
  sampler TEXT, scheduler TEXT, model TEXT, loras TEXT, kind TEXT, seconds REAL, params TEXT, color TEXT,
  fav INTEGER NOT NULL DEFAULT 0, trashed REAL, batch TEXT, rev INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS images_rev ON images(rev);
CREATE TABLE IF NOT EXISTS gone(uid TEXT PRIMARY KEY, rev INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS albums(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS album_images(album INTEGER, image INTEGER, PRIMARY KEY(album, image)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS album_images_image ON album_images(image);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
# what the browser gets of every picture, in this order (texts that repeat are sent once, as a number)
COLUMNS = ("uid", "created", "w", "h", "bytes", "prompt", "seed", "steps", "cfg", "sampler", "scheduler", "model",
           "loras", "kind", "seconds", "color", "fav", "trashed", "batch", "albums")
_SHARED = {"prompt", "sampler", "scheduler", "model", "batch", "loras"}


class Library:
    """Every method here may be called from any thread; the application runs the slow ones off the event loop."""

    def __init__(self, config: Config):
        self.config = config
        self.lock = threading.RLock()
        self.db = sqlite3.connect(config.data / "library.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA cache_size=-4000;" + _SCHEMA)
        self.rev = self.db.execute("SELECT max(coalesce((SELECT max(rev) FROM images),0),"
                                   "coalesce((SELECT max(rev) FROM gone),0))").fetchone()[0]
        self._dirs: dict[str, int] = {}

    # --- small things ---
    def _rel(self, path) -> str:
        try:
            return str(Path(path).relative_to(self.config.home))
        except ValueError:
            return str(path)

    def _abs(self, path: str) -> Path:
        return self.config.home / path  # an absolute path stays as it is

    def _next(self) -> int:
        self.rev += 1
        return self.rev

    def kv(self, key: str, default=None):
        with self.lock:
            row = self.db.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_kv(self, key: str, value) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (key, json.dumps(value)))

    def path(self, uid: str) -> Path | None:
        with self.lock:
            row = self.db.execute("SELECT path FROM images WHERE uid=?", (uid,)).fetchone()
        return self._abs(row[0]) if row else None

    # --- adding ---
    def _insert(self, uid, path, st, w, h, made: dict, **more) -> None:
        loras = [[x.get("name", "?"), x.get("weight", 1)] for x in made.get("loras") or [] if isinstance(x, dict)]
        kind = more.get("kind") or made.get("kind") or ("ref" if made.get("ref") else "init" if made.get("init") else "")
        seed = made.get("seed")
        row = {"uid": uid, "path": self._rel(path), "created": more.get("created") or st.st_mtime,
               "mtime": st.st_mtime_ns, "bytes": st.st_size, "w": w, "h": h,
               "prompt": str(made.get("prompt") or ""), "negative": str(made.get("negative") or ""),
               "seed": seed if isinstance(seed, int) and abs(seed) < 1 << 63 else None, "steps": made.get("steps"),
               "cfg": made.get("cfg"), "sampler": made.get("sampler"), "scheduler": made.get("scheduler"),
               "model": made.get("model"), "loras": json.dumps(loras, ensure_ascii=False) if loras else None,
               "kind": kind, "seconds": more.get("seconds") or made.get("seconds"),
               "params": json.dumps(made, ensure_ascii=False) if made else None, "batch": made.get("batch"),
               "rev": self._next()}
        for k, v in row.items():  # settings from files are whatever somebody wrote there
            if isinstance(v, (list, dict)):
                row[k] = None
        names = ",".join(row)
        sets = ",".join(f"{k}=excluded.{k}" for k in row if k not in ("uid", "path"))
        self.db.execute(f"INSERT INTO images({names}) VALUES({','.join('?' * len(row))}) "
                        f"ON CONFLICT(path) DO UPDATE SET {sets}", tuple(row.values()))

    def add(self, uid: str, path: Path, w: int, h: int, made: dict, seconds: float) -> None:
        """A picture that was just drawn."""
        with self.lock, self.db:
            self._insert(uid, path, path.stat(), w, h, made, seconds=seconds, created=time.time())
            self._dirs.pop(str(path.parent), None)

    def set_colors(self, colors: dict[str, str]) -> None:
        with self.lock, self.db:
            for uid, color in colors.items():
                self.db.execute("UPDATE images SET color=?, rev=? WHERE uid=?", (color, self._next(), uid))

    # --- looking at the folders ---
    def roots(self) -> list[Path]:
        return [self.config.outputs, *(Path(d) for d in self.config["library_dirs"])]

    def _walk(self, changed_only: bool):
        """Yield (folder, pictures in it) of every folder; with changed_only, of those whose date changed since."""
        roots = [str(r) for r in self.roots()]
        if changed_only:
            stack = [r for r in roots if r not in self._dirs]
            for d, stamp in self._dirs.items():
                try:
                    if os.stat(d).st_mtime_ns != stamp:
                        stack.append(d)
                except OSError:
                    stack.append(d)
        else:
            stack = list(roots)
        seen = set()
        while stack:
            d = stack.pop()
            if d in seen:
                continue
            seen.add(d)
            try:
                stamp = os.stat(d).st_mtime_ns
                with os.scandir(d) as it:
                    entries = [e for e in it if not e.name.startswith(".")]
                stack += [e.path for e in entries if e.is_dir(follow_symlinks=False) and not (changed_only and e.path in self._dirs)]
                # Dates come in steps of up to 2 seconds: what is put there in the same step would never be noticed, so
                # look at a folder that has just changed once more
                self._dirs[d] = 0 if abs(time.time_ns() - stamp) < 2_500_000_000 else stamp
                yield d, [e for e in entries if os.path.splitext(e.name)[1].lower() in SUFFIXES and e.is_file()]
            except (FileNotFoundError, NotADirectoryError):
                self._dirs.pop(d, None)
                if d not in roots and any(d.startswith(r + os.sep) and os.path.isdir(r) for r in roots):
                    yield d, []  # deleted; a root that is gone is a drive that is not there now
            except OSError:
                self._dirs[d] = 0
                yield d, None  # inaccessible is not deleted; retry the folder

    def scan(self, full=True, progress=None) -> int:
        """Bring the index in line with the folders. Returns how many entries changed."""
        folders = list(self._walk(not full))
        if not folders:
            return 0
        with self.lock:
            known = {r["path"]: r for r in self.db.execute("SELECT uid,path,mtime,bytes FROM images WHERE trashed IS NULL")}
        by_dir: dict[str, set] = {}
        for p in known:
            by_dir.setdefault(os.path.dirname(str(self._abs(p))), set()).add(p)
        fresh, seen_dirs, inaccessible = [], set(), set()
        for d, entries in folders:
            if entries is None:
                inaccessible.add(d)
                continue
            seen_dirs.add(d)
            here = by_dir.get(d, set())
            for e in entries:
                rel = self._rel(e.path)
                here.discard(rel)
                try:
                    st = e.stat()
                except OSError:
                    self._dirs[d] = 0
                    continue  # an unreadable file is still present
                old = known.get(rel)
                if not old or (old["mtime"], old["bytes"]) != (st.st_mtime_ns, st.st_size):
                    fresh.append((e.path, st))
        if full:  # folders that are gone, but not those on a drive that is not there now
            alive = [str(r) for r in self.roots() if r.is_dir()]
            lost = {p for d, ps in by_dir.items() if d in seen_dirs or not os.path.isdir(d) for p in ps
                    if any(d == r or d.startswith(r + os.sep) for r in alive)
                    or not any(d == str(r) or d.startswith(str(r) + os.sep) for r in self.roots())}
        else:
            lost = {p for d in seen_dirs for p in by_dir.get(d, ())}
        # A permission or I/O error in any ancestor is not proof of removal.
        if inaccessible:
            lost = {p for p in lost if not any(
                os.path.dirname(str(self._abs(p))) == d or
                os.path.dirname(str(self._abs(p))).startswith(d + os.sep) for d in inaccessible)}
        moved = {(known[p]["mtime"], known[p]["bytes"]): p for p in lost}
        changed = 0
        for i in range(0, len(fresh), 200):
            rows = []
            for path, st in fresh[i:i + 200]:
                if time.time_ns() - st.st_mtime_ns < 300_000_000:
                    self._dirs.pop(os.path.dirname(path), None)  # perhaps still being written: next time
                    if not full:
                        continue
                try:
                    info = meta.read(path)
                    rows.append((path, st, info["w"], info["h"], meta.settings(info)))
                except (OSError, ValueError, KeyError, IndexError):
                    continue
            with self.lock, self.db:
                for path, st, w, h, made in rows:
                    old = moved.pop((st.st_mtime_ns, st.st_size), None)
                    if old:  # the same file under another name: it keeps its favourites and albums
                        lost.discard(old)
                        self.db.execute("DELETE FROM images WHERE path=?", (self._rel(path),))
                        self.db.execute("UPDATE images SET path=?, rev=? WHERE path=?", (self._rel(path), self._next(), old))
                    else:
                        uid = hashlib.blake2b(f"{self._rel(path)}|{st.st_mtime_ns}|{st.st_size}".encode(),
                                              digest_size=6).hexdigest()
                        prior = self.db.execute("SELECT uid, bytes, created FROM images WHERE path=?", (self._rel(path),)).fetchone()
                        if prior and prior["bytes"] == st.st_size:  # only its date is new: the folder was copied without dates
                            self._insert(prior["uid"], path, st, w, h, made, created=prior["created"])
                        else:
                            if prior:  # rewritten in place: another picture, so another address
                                self._forget([prior["uid"]])
                            self._insert(uid, path, st, w, h, made)
                    changed += 1
            if progress:
                progress(min(i + 200, len(fresh)), len(fresh))
        if lost:
            with self.lock, self.db:
                self._forget([known[p]["uid"] for p in lost])
            changed += len(lost)
        return changed

    def _forget(self, uids) -> None:
        for uid in uids:
            row = self.db.execute("SELECT id FROM images WHERE uid=?", (uid,)).fetchone()
            if row:
                self.db.execute("DELETE FROM album_images WHERE image=?", (row[0],))
                self.db.execute("DELETE FROM images WHERE id=?", (row[0],))
                self.db.execute("INSERT OR REPLACE INTO gone VALUES(?,?)", (uid, self._next()))
                (self.config.thumbs / uid[:2] / f"{uid}.webp").unlink(missing_ok=True)

    # --- for the browser ---
    def rows(self, since=0) -> dict:
        with self.lock:
            albums: dict[int, list[int]] = {}
            for a, i in self.db.execute("SELECT album, image FROM album_images"):
                albums.setdefault(i, []).append(a)
            shared: dict[str, dict] = {k: {} for k in _SHARED}
            out = []
            for r in self.db.execute(f"SELECT id,{','.join(COLUMNS[:-1])} FROM images WHERE rev>? ORDER BY created DESC, id DESC",
                                     (since,)):
                row = []
                for name in COLUMNS[:-1]:
                    v = r[name]
                    if name in _SHARED and v is not None:
                        v = shared[name].setdefault(v, len(shared[name]))
                    elif name in ("created", "trashed") and v is not None:
                        v = round(v)
                    elif name == "seconds" and v is not None:
                        v = round(v, 1)
                    row.append(v)
                row.append(albums.get(r["id"], 0))
                out.append(row)
            gone = [r[0] for r in self.db.execute("SELECT uid FROM gone WHERE rev>?", (since,))] if since else []
            names = [dict(r) for r in self.db.execute("SELECT id, name FROM albums ORDER BY name")]
            tables = {k: [json.loads(x) for x in v] if k == "loras" else list(v) for k, v in shared.items()}
            return {"rev": self.rev, "since": since, "columns": COLUMNS, "shared": tables, "rows": out, "gone": gone,
                    "albums": names}

    def details(self, uid: str) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT * FROM images WHERE uid=?", (uid,)).fetchone()
        if not r:
            return None
        path = self._abs(r["path"])
        return {"uid": uid, "file": path.name, "folder": self._rel(path.parent), "negative": r["negative"],
                "params": json.loads(r["params"]) if r["params"] else {}}

    # --- changing ---
    def set_fav(self, uids: list[str], fav: bool) -> None:
        with self.lock, self.db:
            for uid in uids:
                self.db.execute("UPDATE images SET fav=?, rev=? WHERE uid=?", (int(fav), self._next(), uid))

    def album(self, action: str, uids: list[str], album=None, name: str = "") -> int | None:
        name = name.strip()[:60]
        with self.lock, self.db:
            if action in ("create", "rename") and not name:
                raise ValueError("名前を入力してください")
            if action == "create":
                self.db.execute("INSERT OR IGNORE INTO albums(name, created) VALUES(?,?)", (name, time.time()))
                album = self.db.execute("SELECT id FROM albums WHERE name=?", (name,)).fetchone()[0]
            elif action == "rename":
                try:
                    self.db.execute("UPDATE albums SET name=? WHERE id=?", (name, album))
                except sqlite3.IntegrityError:
                    raise ValueError("同じ名前のアルバムがあります") from None
            elif action == "delete":  # the pictures stay
                self.db.execute("UPDATE images SET rev=? WHERE id IN (SELECT image FROM album_images WHERE album=?)",
                                (self._next(), album))
                self.db.execute("DELETE FROM album_images WHERE album=?", (album,))
                self.db.execute("DELETE FROM albums WHERE id=?", (album,))
            for uid in uids if action in ("create", "add", "remove") else ():
                row = self.db.execute("SELECT id FROM images WHERE uid=?", (uid,)).fetchone()
                if row and action == "remove":
                    self.db.execute("DELETE FROM album_images WHERE album=? AND image=?", (album, row[0]))
                elif row:
                    self.db.execute("INSERT OR IGNORE INTO album_images VALUES(?,?)", (album, row[0]))
                if row:
                    self.db.execute("UPDATE images SET rev=? WHERE id=?", (self._next(), row[0]))
            self._next()
        return album

    def trash(self, uids: list[str]) -> list[str]:
        """Move pictures to the trash folder; they can be put back from there."""
        done = []
        with self.lock, self.db:
            for uid in uids:
                r = self.db.execute("SELECT id, path, params FROM images WHERE uid=? AND trashed IS NULL", (uid,)).fetchone()
                if not r:
                    continue
                source = self._abs(r["path"])
                target = self.config.trash / f"{uid}{source.suffix}"
                if source.exists():
                    shutil.move(source, target)
                self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (f"trash:{uid}", json.dumps(r["path"])))
                self.db.execute("UPDATE images SET path=?, trashed=?, rev=? WHERE id=?",
                                (self._rel(target), time.time(), self._next(), r["id"]))
                done.append(uid)
        return done

    def restore(self, uids: list[str]) -> list[str]:
        done = []
        with self.lock, self.db:
            for uid in uids:
                r = self.db.execute("SELECT id, path FROM images WHERE uid=? AND trashed IS NOT NULL", (uid,)).fetchone()
                home = self.kv(f"trash:{uid}")
                if not r or not home:
                    continue
                target = self._abs(home)
                target.parent.mkdir(parents=True, exist_ok=True)
                while target.exists():
                    target = target.with_name(f"{target.stem}-r{target.suffix}")
                if self._abs(r["path"]).exists():
                    shutil.move(self._abs(r["path"]), target)
                self.db.execute("UPDATE images SET path=?, trashed=NULL, rev=? WHERE id=?",
                                (self._rel(target), self._next(), r["id"]))
                self.db.execute("DELETE FROM kv WHERE k=?", (f"trash:{uid}",))
                done.append(uid)
        return done

    def purge(self, uids: list[str]) -> int:
        """Delete for good, and only what is in the trash."""
        n = 0
        with self.lock, self.db:
            for uid in uids:
                r = self.db.execute("SELECT path FROM images WHERE uid=? AND trashed IS NOT NULL", (uid,)).fetchone()
                if r:
                    path = self._abs(r["path"])
                    if path.parent == self.config.trash:
                        path.unlink(missing_ok=True)
                    self.db.execute("DELETE FROM kv WHERE k=?", (f"trash:{uid}",))
                    self._forget([uid])
                    n += 1
        return n

    def close(self) -> None:
        with self.lock:
            self.db.close()
