"""Retire legacy SVG cast and adopt the approved sticker artwork. Safe to rerun."""

import json
import sqlite3
import time

from studio.cast import adopt_sticker_cast
from studio.db import Database
from studio.settings import settings


def main():
    cfg = settings()
    db = Database(cfg.data_dir / "studio.sqlite3")
    with db.connect() as c:
        if c.execute("SELECT 1 FROM jobs WHERE state='running' AND lease_until>?", (time.time(),)).fetchone():
            raise ValueError("Tạm dừng sản xuất trước khi đổi dàn nhân vật")
    backup = cfg.data_dir / "runtime/before-sticker-cast.sqlite3"
    if not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(backup) as destination, db.connect() as source:
            source.backup(destination)
    print(json.dumps(adopt_sticker_cast(db), ensure_ascii=True))


if __name__ == "__main__":
    main()
