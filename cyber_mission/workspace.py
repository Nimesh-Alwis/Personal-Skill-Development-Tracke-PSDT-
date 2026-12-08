"""Retain the established workspace path and copy compatible older databases."""

import os
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from .migrations import snapshot
from .schema import VERSION
from .store import Store
from .transfer import validate_snapshot

DATABASE = "cyber_mission.sqlite3"


def open_workspace():
    override = (os.environ.get("TOODLE_DATA_DIR") or os.environ.get("SAJORA_DATA_DIR")
                or os.environ.get("CYBER_MISSION_DATA_DIR"))
    if override:
        return Store(Path(override) / DATABASE, seed_demo=False)
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    target = local / "SAJORA" / "data" / DATABASE
    if not target.exists():
        candidates = (
            local / "ASURA" / "data" / DATABASE,
            local / "ASURA" / DATABASE,
            local / "Cyber Mission" / DATABASE,
        )
        for source in candidates:
            if source.is_file():
                migrate_workspace(source, target)
                break
    store = Store(target, seed_demo=False)
    if Path(store.settings()["backup_location"]) == target.parent / "backups":
        with store.conn:
            store._set_settings({"backup_location": target.parents[1] / "backups"})
    return store


def migrate_workspace(source, target):
    if target.exists():
        return False
    backup_dir = target.parents[1] / "backups"
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as folder:
        stage = Path(folder) / DATABASE
        original = Path(folder) / "original.sqlite3"
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as legacy:
            legacy.execute("PRAGMA trusted_schema=OFF")
            version = legacy.execute("PRAGMA user_version").fetchone()[0]
            if version not in (1, 2, 3, VERSION) or legacy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError(f"The previous workspace could not be validated: {source}")
            if legacy.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError(f"The previous workspace contains invalid relationships: {source}")
            snapshot(legacy, original)
        shutil.copyfile(original, stage)
        staged_store = Store(stage, seed_demo=False)
        try:
            reference = Store(Path(folder) / "reference.sqlite3", seed_demo=False)
            try:
                validate_snapshot(reference, staged_store.conn)
            finally:
                reference.close()
            if Path(staged_store.settings()["backup_location"]) in (
                source.parent / "backups", source.parent.parent / "backups"
            ):
                with staged_store.conn:
                    staged_store._set_settings({"backup_location": backup_dir})
        finally:
            staged_store.close()
        # Back up the original schema and data before publishing the migrated copy.
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup_dir.mkdir(parents=True, exist_ok=True)
        os.replace(original, backup_dir / f"toodle-before-migration-{stamp}.sqlite3")
        try:
            os.link(stage, target)
        except FileExistsError:
            return False
    return True
