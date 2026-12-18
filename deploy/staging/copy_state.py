"""Copy a stopped staging release and verify its live SQLite databases."""

import argparse
from contextlib import closing
from pathlib import Path
from shutil import copy2
import sqlite3


SQLITE_FILES = {"pharmagent.db", "chat_memory.db"}
SQLITE_SIDECARS = {
    f"{database}{suffix}"
    for database in SQLITE_FILES
    for suffix in ("-wal", "-shm", "-journal")
}


def snapshot(source, destination):
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
        with closing(sqlite3.connect(destination)) as copy:
            original.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError(f"SQLite integrity check failed for {source.name}.")


def copy_tree(source, destination):
    if source.is_symlink():
        raise RuntimeError("Staging data contains an unsupported symbolic link.")
    if source.is_dir():
        destination.mkdir(exist_ok=True)
        for entry in source.iterdir():
            copy_tree(entry, destination / entry.name)
    elif source.is_file():
        copy2(source, destination)
    else:
        raise RuntimeError("Staging data contains an unsupported file type.")


def copy_state(source, destination, backups):
    if not (source / "pharmagent.db").is_file():
        raise RuntimeError("Current staging database is missing.")
    backups.mkdir(mode=0o700)
    for entry in source.iterdir():
        if entry.name in {"demo", "whisper_models", ".cache"} | SQLITE_SIDECARS:
            continue
        if entry.name in SQLITE_FILES:
            if entry.is_symlink() or not entry.is_file():
                raise RuntimeError(f"Unexpected SQLite file type for {entry.name}.")
            verified = backups / entry.name
            snapshot(entry, verified)
            copy2(verified, destination / entry.name)
        else:
            copy_tree(entry, destination / entry.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("backups", type=Path)
    options = parser.parse_args()
    copy_state(options.source, options.destination, options.backups)
