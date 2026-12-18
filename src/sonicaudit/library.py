"""Per-user scan index, bounded history and durable quarantine catalog."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
import uuid
import zlib
from contextlib import closing, contextmanager
from pathlib import Path


def database_path() -> Path:
	override = os.getenv("SONICAUDIT_DB")
	if override:
		return Path(override).expanduser()
	base = Path.home() / ".local" / "share"
	if sys.platform == "win32":
		base = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
	elif sys.platform == "darwin":
		base = Path.home() / "Library" / "Application Support"
	else:
		base = Path(os.getenv("XDG_DATA_HOME", base))
	return base / "SonicAudit" / "library.sqlite3"


@contextmanager
def connect(path: Path):
	path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
	with closing(sqlite3.connect(path, timeout=10)) as db, db:
		db.execute("""CREATE TABLE IF NOT EXISTS tracks (
			root TEXT, path TEXT, stamp TEXT, profile TEXT, data TEXT,
			PRIMARY KEY(root, path))""")
		db.execute("""CREATE TABLE IF NOT EXISTS quarantine (
			id TEXT PRIMARY KEY, path TEXT, digest TEXT, created REAL, identity TEXT)""")
		if not any(row[1] == "identity" for row in db.execute("PRAGMA table_info(quarantine)")):
			db.execute("ALTER TABLE quarantine ADD COLUMN identity TEXT")
		db.execute("""CREATE TABLE IF NOT EXISTS scans (
			id TEXT PRIMARY KEY, finished REAL, summary TEXT, report BLOB)""")
		yield db


def load(path: Path, root: str) -> dict:
	with connect(path) as db:
		return {
			row[0]: row[1:]
			for row in db.execute(
				"SELECT path, stamp, profile, data FROM tracks WHERE root=?", (root,)
			)
		}


def _snapshot(report, findings, cancelled):
	# Stream batches to avoid materializing every finding dict and the full JSON
	# string and byte buffer simultaneously.
	compressor = zlib.compressobj(level=2)
	header = {k: v for k, v in report.items() if k != "findings"}
	output = bytearray(compressor.compress(json.dumps(header).encode()[:-1] + b',"findings":['))
	for offset in range(0, len(findings), 512):
		if cancelled():
			return None
		batch = [item.to_dict() for item in findings[offset:offset + 512]]
		chunk = json.dumps(batch, ensure_ascii=False).encode()[1:-1]
		output.extend(compressor.compress((b"," if offset else b"") + chunk))
	output.extend(compressor.compress(b"]}"))
	output.extend(compressor.flush())
	return output


def save(
	path: Path, root: str, updates: dict, removed: set, summary: dict, report: dict,
	*, findings, cancelled,
):
	"""Commit a completed index delta and its read-only snapshot together."""
	snapshot = _snapshot(report, findings, cancelled)
	if snapshot is None or cancelled():
		return
	summary.update(id=uuid.uuid4().hex, finished=time.time(), directory=root)
	with connect(path) as db:
		db.executemany("DELETE FROM tracks WHERE root=? AND path=?", ((root, p) for p in removed))
		db.executemany(
			"INSERT OR REPLACE INTO tracks VALUES (?,?,?,?,?)",
			((root, p, *values) for p, values in updates.items()),
		)
		db.execute(
			"INSERT INTO scans VALUES (?,?,?,?)",
			(
				summary["id"],
				summary["finished"],
				json.dumps(summary),
				snapshot,
			),
		)
		db.execute("""DELETE FROM scans WHERE id IN
			(SELECT id FROM scans ORDER BY finished DESC LIMIT -1 OFFSET 30)""")
		if cancelled():
			db.rollback()


def history(path: Path) -> list:
	with connect(path) as db:
		return [
			json.loads(row[0])
			for row in db.execute("SELECT summary FROM scans ORDER BY finished DESC")
		]


def snapshot(path: Path, scan_id: str) -> dict | None:
	with connect(path) as db:
		row = db.execute("SELECT report FROM scans WHERE id=?", (scan_id,)).fetchone()
	return json.loads(zlib.decompress(row[0])) if row else None
