"""Reversible isolation of explicitly selected exact duplicates on the same volume."""

from __future__ import annotations

import os
import sqlite3
import stat
import time
import uuid
from pathlib import Path

from sonicaudit.duplicates import digest
from sonicaudit.library import connect


def _location(source: Path, entry: str) -> Path:
	if not source.is_absolute() or source.name in {"", ".."} or uuid.UUID(entry).hex != entry:
		raise ValueError("Invalid quarantine path")
	folder = source.parent / ".sonicaudit-quarantine"
	try:
		redirected = source.parent.resolve() != source.parent or folder.resolve() != folder
	except RuntimeError as exc:
		raise ValueError("Invalid directory link") from exc
	if redirected or folder.is_symlink():
		raise ValueError("Refusing a redirected quarantine directory")
	return folder / entry


def _identity(path: Path) -> tuple:
	info = path.lstat()
	if not stat.S_ISREG(info.st_mode):
		raise ValueError("Only regular files can be moved")
	return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink


def _key(identity: tuple) -> str:
	return f"{identity[0]}:{identity[1]}"


def _verify(path: Path, expected: str, links: int = 1) -> tuple:
	before = _identity(path)
	if before[-1] != links:
		raise ValueError("Unexpected hard links")
	if digest(path, lambda: False) != expected or _identity(path) != before:
		raise ValueError("File changed. Re-scan before moving it.")
	return before


def _check_pair(source: Path, target: Path, verified: tuple) -> None:
	# Link creation changes ctime and link count, but not file ID, size or mtime.
	current = _identity(source)
	if current[:4] != verified[:4] or current[-1] != 2 or _identity(target) != current:
		raise ValueError("File changed during move")


def _move(source: Path, target: Path, verified: tuple, keeper=None) -> None:
	# Never replace an existing name. A crash between these operations leaves
	# both links, which restore can reconcile using the durable catalog.
	os.link(source, target)
	original, stored = (source, target) if keeper else (target, source)
	_location(original, stored.name)
	_check_pair(source, target, verified)
	try:
		if keeper and _identity(keeper[0]) != keeper[1]:
			raise ValueError("Retained copy changed")
		source.unlink()
	except (OSError, ValueError):
		_check_pair(source, target, verified)
		target.unlink()
		raise


def isolate(database: Path, group: dict, index: int) -> str:
	if group["kind"] != "exact" or index < 0 or index >= len(group["tracks"]):
		raise ValueError("Only exact duplicates are eligible")
	item = group["tracks"][index]
	source = Path(item["path"])
	expected = item["sha256"]
	entry = uuid.uuid4().hex
	target = _location(source, entry)
	for other in group["tracks"]:
		if other == item:
			continue
		keeper = Path(other["path"])
		try:
			if keeper.resolve() != keeper or keeper.samefile(source):
				continue
			keeper_id = _verify(keeper, expected)
			break
		except (OSError, ValueError, RuntimeError):
			continue
	else:
		raise ValueError("No other verified copy remains. Re-scan first.")
	source_id = _verify(source, expected)
	if not source_id[1] or _key(source_id) != item["identity"]:
		raise ValueError("File identity changed. Re-scan first.")
	target.parent.mkdir(mode=0o700, exist_ok=True)
	_location(source, entry)
	with connect(database) as db:
		db.execute(
			"INSERT INTO quarantine VALUES (?,?,?,?,?)",
			(entry, str(source), expected, time.time(), _key(source_id)),
		)
	try:
		# Serialize the final existence check across application instances.
		with connect(database) as db:
			db.execute("BEGIN IMMEDIATE")
			# A concurrent restore may have closed this pending entry.
			if not db.execute("SELECT 1 FROM quarantine WHERE id=?", (entry,)).fetchone():
				raise ValueError("Isolation cancelled")
			_location(source, entry)
			if (
				keeper.resolve() != keeper
				or _identity(keeper) != keeper_id
				or _identity(source) != source_id
			):
				raise ValueError("File changed. Re-scan first.")
			_move(source, target, source_id, (keeper, keeper_id))
	except (OSError, ValueError, sqlite3.Error):
		if not os.path.lexists(target):
			with connect(database) as db:
				db.execute("DELETE FROM quarantine WHERE id=?", (entry,))
		raise
	return entry


def entries(database: Path) -> list:
	with connect(database) as db:
		rows = db.execute("SELECT id,path,created FROM quarantine ORDER BY created DESC")
		return [{"id": key, "path": path, "created": created} for key, path, created in rows]


def restore(database: Path, entry: str) -> None:
	query = "SELECT path,digest,identity FROM quarantine WHERE id=?"
	with connect(database) as db:
		row = db.execute(query, (entry,)).fetchone()
	if row is None:
		raise ValueError("Unknown quarantine item")
	source = Path(row[0])
	stored = _location(source, entry)
	# Hash outside the SQLite write transaction. A crash can leave just the
	# original (before isolation or after restore), both names, or just stored.
	try:
		info = _identity(stored)
	except FileNotFoundError:
		path = source
		links = 1
	else:
		path = stored
		links = info[-1]
		if links not in (1, 2):
			raise ValueError("Unexpected hard links")
	verified = _verify(path, row[1], links)
	if row[2] != _key(verified) and (row[2] is not None or path == source or links == 2):
		raise ValueError("Quarantine file identity changed")

	with connect(database) as db:
		db.execute("BEGIN IMMEDIATE")
		_location(source, entry)
		if db.execute(query, (entry,)).fetchone() != row or _identity(path) != verified:
			raise ValueError("Quarantine item changed")
		if path == source:
			if os.path.lexists(stored):
				raise ValueError("Quarantine item reappeared")
		elif links == 2:
			_check_pair(stored, source, verified)
			stored.unlink()
		else:
			_move(stored, source, verified)
		db.execute("DELETE FROM quarantine WHERE id=?", (entry,))
