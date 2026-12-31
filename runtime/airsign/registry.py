"""Single-user SQLite registry. No tool execution or permission grants."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from .contracts import Agent, Binding, Mandate, Session, Workspace


@contextmanager
def registry(
    database: Path, root: Path, owner: str, *, register: bool = False
) -> Iterator["Registry"]:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Workspace root must be a directory")
    database.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(database, timeout=5)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS projects(
              root TEXT PRIMARY KEY, owner TEXT NOT NULL, id TEXT UNIQUE NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS sessions(
              project TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
              record TEXT NOT NULL, PRIMARY KEY(project,id,revision))""")
            db.execute("""CREATE TABLE IF NOT EXISTS receipts(
              project TEXT NOT NULL, session TEXT NOT NULL, sequence INTEGER NOT NULL,
              action TEXT NOT NULL, kind TEXT NOT NULL, record TEXT NOT NULL,
              PRIMARY KEY(project,session,sequence), UNIQUE(project,session,action,kind))""")
            row = db.execute(
                "SELECT owner,id FROM projects WHERE root=?", (str(root),)
            ).fetchone()
            if row is None:
                if not register:
                    raise ValueError("Run airsign init in this workspace first")
                project_id = uuid4()
                db.execute(
                    "INSERT INTO projects VALUES(?,?,?)",
                    (str(root), owner, str(project_id)),
                )
            else:
                if row[0] != owner:
                    raise ValueError("Workspace owner mismatch")
                project_id = UUID(row[1])
            workspace = Workspace(project_id=project_id, root=root, owner=owner)
            yield Registry(db, workspace)
    finally:
        db.close()


class Registry:
    def __init__(self, db: sqlite3.Connection, workspace: Workspace):
        self.db = db
        self.workspace = workspace

    def _record(self, binding: Binding, agent: Agent, mandate: Mandate) -> Session:
        session = Session(
            binding=binding, agent=agent, mandate=mandate, recorded_at=datetime.now(UTC)
        )
        self.db.execute(
            "INSERT INTO sessions VALUES(?,?,?,?)",
            (
                str(binding.project_id),
                str(binding.session_id),
                binding.revision,
                session.model_dump_json(),
            ),
        )
        return session

    def start(self, provider: str, name: str, mandate: Mandate) -> Session:
        binding = Binding(
            project_id=self.workspace.project_id, session_id=uuid4(), revision=1
        )
        return self._record(
            binding, Agent(provider=provider, name=name, instance_id=uuid4()), mandate
        )

    def get(self, session_id: UUID, revision: int | None = None) -> Session:
        row = self.db.execute(
            """SELECT revision,record FROM sessions
          WHERE project=? AND id=? AND (? IS NULL OR revision=?)
          ORDER BY revision DESC LIMIT 1""",
            (str(self.workspace.project_id), str(session_id), revision, revision),
        ).fetchone()
        if row is None:
            raise ValueError("Session or revision unavailable in this workspace")
        session = Session.model_validate_json(row[1])
        expected = Binding(
            project_id=self.workspace.project_id, session_id=session_id, revision=row[0]
        )
        if session.binding != expected:
            raise ValueError("Stored session binding mismatch")
        return session

    def require_current(self, session_id: UUID, binding: Binding) -> Session:
        current = self.get(session_id)
        if current.binding != binding:
            raise ValueError(
                "Session, workspace or revision mismatch. Reload the session."
            )
        return current

    def revise(self, session_id: UUID, binding: Binding, mandate: Mandate) -> Session:
        current = self.require_current(session_id, binding)
        updated = Binding(
            project_id=self.workspace.project_id,
            session_id=session_id,
            revision=binding.revision + 1,
        )
        return self._record(updated, current.agent, mandate)
