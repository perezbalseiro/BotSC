"""Almacenamiento en SQLite: códigos pendientes y usuarios verificados."""
from __future__ import annotations

import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS pending (
    discord_id INTEGER PRIMARY KEY,
    handle     TEXT NOT NULL,
    code       TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS verified (
    discord_id  INTEGER PRIMARY KEY,
    handle      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    in_org      INTEGER NOT NULL DEFAULT 0,
    org_rank    TEXT NOT NULL DEFAULT '',
    verified_at INTEGER NOT NULL,
    checked_at  INTEGER NOT NULL
);
"""


class DB:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(verified)")}
        if "discord_name" not in cols:  # bases de datos de versiones anteriores
            self.conn.execute("ALTER TABLE verified ADD COLUMN discord_name TEXT NOT NULL DEFAULT ''")
            self.conn.commit()

    # --- pendientes ---
    def set_pending(self, discord_id: int, handle: str, code: str) -> None:
        self.conn.execute(
            "REPLACE INTO pending VALUES (?, ?, ?, ?)",
            (discord_id, handle, code, int(time.time())),
        )
        self.conn.commit()

    def get_pending(self, discord_id: int, max_age: int):
        row = self.conn.execute("SELECT * FROM pending WHERE discord_id=?", (discord_id,)).fetchone()
        if row and time.time() - row["created_at"] > max_age:
            self.delete_pending(discord_id)
            return None
        return row

    def purge_pending(self, max_age: int) -> None:
        """Borra los códigos caducados."""
        self.conn.execute("DELETE FROM pending WHERE created_at < ?", (int(time.time()) - max_age,))
        self.conn.commit()

    def delete_pending(self, discord_id: int) -> None:
        self.conn.execute("DELETE FROM pending WHERE discord_id=?", (discord_id,))
        self.conn.commit()

    # --- verificados ---
    def owner_of_handle(self, handle: str):
        row = self.conn.execute("SELECT discord_id FROM verified WHERE handle=?", (handle,)).fetchone()
        return row["discord_id"] if row else None

    def save_verified(self, discord_id: int, handle: str, in_org: bool, rank: str, discord_name: str = "") -> None:
        now = int(time.time())
        self.conn.execute(
            """INSERT INTO verified (discord_id, handle, in_org, org_rank, verified_at, checked_at, discord_name)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(discord_id) DO UPDATE SET handle=excluded.handle, in_org=excluded.in_org,
               org_rank=excluded.org_rank, checked_at=excluded.checked_at,
               discord_name=CASE WHEN excluded.discord_name != '' THEN excluded.discord_name ELSE discord_name END""",
            (discord_id, handle, int(in_org), rank, now, now, discord_name),
        )
        self.conn.commit()

    def get_verified(self, discord_id: int):
        return self.conn.execute("SELECT * FROM verified WHERE discord_id=?", (discord_id,)).fetchone()

    def all_verified(self):
        return self.conn.execute("SELECT * FROM verified").fetchall()

    def delete_verified(self, discord_id: int) -> None:
        self.conn.execute("DELETE FROM verified WHERE discord_id=?", (discord_id,))
        self.conn.commit()
