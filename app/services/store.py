"""Conversaciones, guardadas en SQLite."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.schemas import (
    Attachment, Conversation, ConversationSummary, Message, Project, ProjectChanges,
)

TITLE_LENGTH = 48

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    position INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_files (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_by_conversation ON messages(conversation_id, position);
"""


class ConversationStore:
    def __init__(self, path: Path | str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)
        self._add_missing_columns()

    def close(self) -> None:
        self._db.close()

    def _add_missing_columns(self) -> None:
        """Adapta las bases de datos creadas con versiones anteriores."""
        wanted = [
            # Al borrar un proyecto, SQLite deja este campo vacío en sus conversaciones.
            ("conversations", "project_id", "TEXT REFERENCES projects(id) ON DELETE SET NULL"),
            ("projects", "instructions", "TEXT NOT NULL DEFAULT ''"),
            ("projects", "local_only", "INTEGER NOT NULL DEFAULT 0"),
        ]
        with self._db:
            for table, column, definition in wanted:
                existing = [row["name"] for row in self._db.execute(f"PRAGMA table_info({table})")]
                if column not in existing:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    # ---------- Proyectos ----------

    def list_projects(self) -> list[Project]:
        rows = self._db.execute("SELECT * FROM projects ORDER BY created_at").fetchall()
        return [Project(**row, files=self._files(row["id"])) for row in rows]

    def get_project(self, project_id: str) -> Project | None:
        row = self._db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return Project(**row, files=self._files(project_id)) if row else None

    def create_project(self, name: str) -> Project:
        project = Project(name=name)
        with self._db:
            self._db.execute("INSERT INTO projects (id, name, created_at) VALUES (?, ?, ?)",
                             (project.id, project.name, project.created_at.isoformat()))
        return project

    def update_project(self, project_id: str, changes: ProjectChanges) -> None:
        values = changes.model_dump(exclude_none=True)
        if not values:
            return
        # Los nombres de columna salen de ProjectChanges, nunca de lo que envía el navegador.
        columns = ", ".join(f"{name} = ?" for name in values)
        with self._db:
            self._db.execute(f"UPDATE projects SET {columns} WHERE id = ?", (*values.values(), project_id))

    def delete_project(self, project_id: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM projects WHERE id = ?", (project_id,))

    def _files(self, project_id: str) -> list[Attachment]:
        rows = self._db.execute(
            "SELECT data FROM project_files WHERE project_id = ? ORDER BY rowid", (project_id,))
        return [Attachment.model_validate_json(row["data"]) for row in rows]

    def add_project_file(self, project_id: str, file: Attachment) -> None:
        with self._db:
            self._db.execute("INSERT INTO project_files (id, project_id, data) VALUES (?, ?, ?)",
                             (file.id, project_id, file.model_dump_json()))

    def delete_project_file(self, project_id: str, file_id: str) -> bool:
        with self._db:
            deleted = self._db.execute("DELETE FROM project_files WHERE id = ? AND project_id = ?",
                                       (file_id, project_id))
        return deleted.rowcount > 0

    # ---------- Conversaciones ----------

    def create(self, project_id: str | None = None) -> Conversation:
        c = Conversation(project_id=project_id)
        with self._db:
            self._db.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at, project_id) VALUES (?, ?, ?, ?, ?)",
                (c.id, c.title, c.created_at.isoformat(), c.updated_at.isoformat(), project_id))
        return c

    def move(self, conversation_id: str, project_id: str | None) -> None:
        with self._db:
            self._db.execute("UPDATE conversations SET project_id = ? WHERE id = ?",
                             (project_id, conversation_id))

    def list(self) -> list[ConversationSummary]:
        rows = self._db.execute(
            "SELECT id, title, project_id, updated_at FROM conversations ORDER BY updated_at DESC")
        return [ConversationSummary(**row) for row in rows]

    def get(self, conversation_id: str) -> Conversation | None:
        row = self._db.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        if row is None:
            return None
        messages = self._db.execute(
            "SELECT data FROM messages WHERE conversation_id = ? ORDER BY position", (conversation_id,))
        return Conversation(**row, messages=[Message.model_validate_json(m["data"]) for m in messages])

    def delete(self, conversation_id: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def used_attachment_ids(self) -> set[str]:
        ids: set[str] = set()
        for row in self._db.execute("SELECT data FROM messages"):
            ids.update(a.id for a in Message.model_validate_json(row["data"]).attachments)
        for row in self._db.execute("SELECT id FROM project_files"):
            ids.add(row["id"])
        return ids

    def attachment_used(self, attachment_id: str) -> bool:
        return attachment_id in self.used_attachment_ids()

    def add_message(self, conversation_id: str, message: Message) -> None:
        conversation = self.get(conversation_id)
        if conversation is None:  # borrada mientras el modelo respondía
            return
        title = conversation.title
        if not conversation.messages:
            title = " ".join(message.content.split())
            if len(title) > TITLE_LENGTH:
                title = title[:TITLE_LENGTH].rstrip() + "…"
        with self._db:
            self._db.execute("INSERT INTO messages (conversation_id, data) VALUES (?, ?)",
                             (conversation_id, message.model_dump_json()))
            self._db.execute("UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                             (title, datetime.now(timezone.utc).isoformat(), conversation_id))