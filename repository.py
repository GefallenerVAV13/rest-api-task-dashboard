import sqlite3
from contextlib import closing


def as_task(row):
    return {"id": row[0], "title": row[1], "done": bool(row[2])}


class TaskRepository:
    """Хранилище задач. Каждая операция открывает своё подключение."""

    def __init__(self, path):
        self.path = path

    def initialize(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0 CHECK(done IN (0, 1)),
                    version INTEGER NOT NULL DEFAULT 1
                )
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(tasks)")}
            if "version" not in columns:
                db.execute("ALTER TABLE tasks ADD COLUMN version INTEGER NOT NULL DEFAULT 1")

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id, title, done FROM tasks ORDER BY id")
            return [as_task(row) for row in rows]

    def progress(self):
        with closing(sqlite3.connect(self.path)) as db:
            total, completed = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(done), 0) FROM tasks"
            ).fetchone()
        percent = round(100 * completed / total, 1) if total else 0.0
        return {"total": total, "completed": completed, "percent": percent}

    def create(self, title):
        with closing(sqlite3.connect(self.path)) as db, db:
            cursor = db.execute(
                "INSERT INTO tasks(title) VALUES (?)",
                (title,),
            )
            return {
                "id": cursor.lastrowid,
                "title": title,
                "done": False,
            }

    def get(self, task_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT id, title, done, version FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            return (as_task(row), row[3]) if row is not None else None

    def set_done(self, task_id, done, versions=None):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT version FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if current is None:
                return "missing", None
            if versions is not None and current[0] not in versions:
                return "stale", None
            row = db.execute(
                """UPDATE tasks SET done = ?, version = version + (done != ?)
                   WHERE id = ? RETURNING id, title, done, version""",
                (done, done, task_id),
            ).fetchone()
            return "updated", (as_task(row), row[3])

    def batch_set_done(self, task_ids, done):
        placeholders = ",".join("?" for _ in task_ids)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            found = {row[0] for row in db.execute(
                f"SELECT id FROM tasks WHERE id IN ({placeholders})", task_ids
            )}
            missing = [task_id for task_id in task_ids if task_id not in found]
            if missing:
                return [], missing
            db.execute(
                f"""UPDATE tasks SET done = ?, version = version + 1
                    WHERE id IN ({placeholders}) AND done != ?""",
                (done, *task_ids, done),
            )
            rows = db.execute(
                f"SELECT id, title, done FROM tasks WHERE id IN ({placeholders})",
                task_ids,
            )
            by_id = {row[0]: as_task(row) for row in rows}
            return [by_id[task_id] for task_id in task_ids], []

    def delete(self, task_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            cursor = db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            return cursor.rowcount == 1
