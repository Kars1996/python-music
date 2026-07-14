import sqlite3
import os
from contextlib import contextmanager

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library.db") # can change as needed

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    path          TEXT UNIQUE NOT NULL,
    title         TEXT NOT NULL,
    artist        TEXT NOT NULL DEFAULT 'Unknown Artist',
    album         TEXT NOT NULL DEFAULT 'Unknown Album',
    genre         TEXT DEFAULT '',
    track_no      INTEGER DEFAULT 0,
    duration      REAL DEFAULT 0,
    cover_art     BLOB,
    date_added    TEXT DEFAULT (datetime('now')),
    file_missing  INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS playlists (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT UNIQUE NOT NULL,
    date_created  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS playlist_tracks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    playlist_id   INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id      INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS queue (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id      INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS app_state (
    key           TEXT PRIMARY KEY,
    value         TEXT
);

CREATE INDEX IF NOT EXISTS idx_playlist_tracks_playlist ON playlist_tracks(playlist_id, position);
CREATE INDEX IF NOT EXISTS idx_queue_position ON queue(position);
CREATE INDEX IF NOT EXISTS idx_tracks_artist ON tracks(artist);
CREATE INDEX IF NOT EXISTS idx_tracks_album ON tracks(album);
"""


class Database:
    def __init__(self, path=DB_PATH):
        self.path = path
        self._init_schema()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self):
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    #region tracks
    def upsert_track(self, meta: dict) -> int:
        # insert/update track, retrusn id
        with self._conn() as conn:
            cur = conn.execute("SELECT id FROM tracks WHERE path = ?", (meta["path"],))
            row = cur.fetchone()
            if row:
                conn.execute(
                    """UPDATE tracks SET title=?, artist=?, album=?, genre=?,
                       track_no=?, duration=?, cover_art=?, file_missing=0
                       WHERE id=?""",
                    (
                        meta["title"],
                        meta["artist"],
                        meta["album"],
                        meta["genre"],
                        meta["track_no"],
                        meta["duration"],
                        meta["cover_art"],
                        row["id"],
                    ),
                )
                return row["id"]
            else:
                cur = conn.execute(
                    """INSERT INTO tracks (path, title, artist, album, genre, track_no, duration, cover_art)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        meta["path"],
                        meta["title"],
                        meta["artist"],
                        meta["album"],
                        meta["genre"],
                        meta["track_no"],
                        meta["duration"],
                        meta["cover_art"],
                    ),
                )
                return cur.lastrowid

    def get_all_tracks(self, order_by="artist"):
        allowed = {"artist", "title", "album", "date_added", "duration"}
        if order_by not in allowed:
            order_by = "artist"
        with self._conn() as conn:
            cur = conn.execute(
                f"SELECT id, path, title, artist, album, genre, track_no, duration, "
                f"date_added, file_missing FROM tracks ORDER BY {order_by} COLLATE NOCASE, album COLLATE NOCASE, track_no"
            )
            return [dict(r) for r in cur.fetchall()]

    def get_track(self, track_id):
        with self._conn() as conn:
            cur = conn.execute("SELECT * FROM tracks WHERE id=?", (track_id,))
            row = cur.fetchone()
            return dict(row) if row else None

    def get_cover_art(self, track_id):
        with self._conn() as conn:
            cur = conn.execute("SELECT cover_art FROM tracks WHERE id=?", (track_id,))
            row = cur.fetchone()
            return row["cover_art"] if row else None

    def delete_track(self, track_id):
        with self._conn() as conn:
            conn.execute("DELETE FROM tracks WHERE id=?", (track_id,))

    def mark_missing(self, track_id):
        with self._conn() as conn:
            conn.execute("UPDATE tracks SET file_missing=1 WHERE id=?", (track_id,))

    def search_tracks(self, query):
        like = f"%{query}%"
        with self._conn() as conn:
            cur = conn.execute(
                """SELECT id, path, title, artist, album, genre, track_no, duration, date_added, file_missing
                   FROM tracks WHERE title LIKE ? OR artist LIKE ? OR album LIKE ?
                   ORDER BY artist COLLATE NOCASE, album COLLATE NOCASE, track_no""",
                (like, like, like),
            )
            return [dict(r) for r in cur.fetchall()]

    def track_count(self):
        with self._conn() as conn:
            return conn.execute("SELECT COUNT(*) c FROM tracks").fetchone()["c"]

    #region playlists
    def create_playlist(self, name):
        with self._conn() as conn:
            cur = conn.execute("INSERT INTO playlists (name) VALUES (?)", (name,))
            return cur.lastrowid

    def rename_playlist(self, playlist_id, new_name):
        with self._conn() as conn:
            conn.execute(
                "UPDATE playlists SET name=? WHERE id=?", (new_name, playlist_id)
            )

    def delete_playlist(self, playlist_id):
        with self._conn() as conn:
            conn.execute("DELETE FROM playlists WHERE id=?", (playlist_id,))

    def get_playlists(self):
        with self._conn() as conn:
            cur = conn.execute(
                """SELECT p.id, p.name, p.date_created, COUNT(pt.id) as track_count
                   FROM playlists p LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
                   GROUP BY p.id ORDER BY p.name COLLATE NOCASE"""
            )
            return [dict(r) for r in cur.fetchall()]

    def get_playlist_tracks(self, playlist_id):
        with self._conn() as conn:
            cur = conn.execute(
                """SELECT t.id, t.path, t.title, t.artist, t.album, t.genre, t.track_no,
                          t.duration, t.file_missing, pt.position, pt.id as pt_id
                   FROM playlist_tracks pt JOIN tracks t ON t.id = pt.track_id
                   WHERE pt.playlist_id = ? ORDER BY pt.position""",
                (playlist_id,),
            )
            return [dict(r) for r in cur.fetchall()]

    def add_tracks_to_playlist(self, playlist_id, track_ids):
        with self._conn() as conn:
            cur = conn.execute(
                "SELECT COALESCE(MAX(position), -1) m FROM playlist_tracks WHERE playlist_id=?",
                (playlist_id,),
            )
            next_pos = cur.fetchone()["m"] + 1
            for i, tid in enumerate(track_ids):
                conn.execute(
                    "INSERT INTO playlist_tracks (playlist_id, track_id, position) VALUES (?, ?, ?)",
                    (playlist_id, tid, next_pos + i),
                )

    def remove_from_playlist(self, pt_id):
        with self._conn() as conn:
            conn.execute("DELETE FROM playlist_tracks WHERE id=?", (pt_id,))

    def reorder_playlist(self, playlist_id, ordered_pt_ids):
        """ordered_pt_ids: list of playlist_tracks.id in the new desired order."""
        with self._conn() as conn:
            for pos, pt_id in enumerate(ordered_pt_ids):
                conn.execute(
                    "UPDATE playlist_tracks SET position=? WHERE id=? AND playlist_id=?",
                    (pos, pt_id, playlist_id),
                )

    #region queue
    def get_queue(self):
        with self._conn() as conn:
            cur = conn.execute(
                """SELECT q.id as q_id, q.position, t.id, t.path, t.title, t.artist,
                          t.album, t.duration, t.file_missing
                   FROM queue q JOIN tracks t ON t.id = q.track_id
                   ORDER BY q.position"""
            )
            return [dict(r) for r in cur.fetchall()]

    def set_queue(self, track_ids):
        with self._conn() as conn:
            conn.execute("DELETE FROM queue")
            for pos, tid in enumerate(track_ids):
                conn.execute(
                    "INSERT INTO queue (track_id, position) VALUES (?, ?)", (tid, pos)
                )

    def append_to_queue(self, track_ids):
        with self._conn() as conn:
            cur = conn.execute("SELECT COALESCE(MAX(position), -1) m FROM queue")
            next_pos = cur.fetchone()["m"] + 1
            for i, tid in enumerate(track_ids):
                conn.execute(
                    "INSERT INTO queue (track_id, position) VALUES (?, ?)",
                    (tid, next_pos + i),
                )

    def remove_from_queue(self, q_id):
        with self._conn() as conn:
            conn.execute("DELETE FROM queue WHERE id=?", (q_id,))

    def reorder_queue(self, ordered_q_ids):
        with self._conn() as conn:
            for pos, q_id in enumerate(ordered_q_ids):
                conn.execute("UPDATE queue SET position=? WHERE id=?", (pos, q_id))

    def clear_queue(self):
        with self._conn() as conn:
            conn.execute("DELETE FROM queue")

    #region app state
    def set_state(self, key, value):
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO app_state (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )

    def get_state(self, key, default=None):
        with self._conn() as conn:
            cur = conn.execute("SELECT value FROM app_state WHERE key=?", (key,))
            row = cur.fetchone()
            return row["value"] if row else default
