import asyncio
import json
import os
import sqlite3
from datetime import datetime
from typing import Any


from src.storage.agent_db import resolve_agent_db_path


class ConversationStore:
    def __init__(self, db_path: str):
        self._db_path = resolve_agent_db_path(db_path)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._db_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def _init_db(self):
        os.makedirs(os.path.dirname(self._db_path) or ".", exist_ok=True)
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            metadata TEXT
        )
        """)
        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_user_session ON conversations (user_id, session_id, timestamp)
        """)
        connection.commit()
        connection.close()

    async def save_message(self, user_id, session_id, role, content, metadata: dict[str, Any] | None = None):
        await asyncio.to_thread(self._save_message_sync, user_id, session_id, role, content, metadata)

    def _save_message_sync(self, user_id, session_id, role, content, metadata: dict[str, Any] | None):
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute("""
        INSERT INTO conversations (user_id, session_id, role, content, timestamp, metadata)
        VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, session_id, role, content, datetime.now().isoformat(), json.dumps(metadata) if metadata else None))
        connection.commit()
        connection.close()

    async def get_session_recent_messages(
        self,
        user_id: str,
        session_id: str,
        limit: int,
        checkpoint: int = 0,
        overlap_before: int = 0,
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(
            self._get_session_recent_messages_sync,
            user_id,
            session_id,
            limit,
            checkpoint,
            overlap_before,
        )

    def _get_session_recent_messages_sync(
        self,
        user_id: str,
        session_id: str,
        limit: int,
        checkpoint: int = 0,
        overlap_before: int = 0,
    ) -> list[dict[str, Any]]:
        connection = self._get_connection()
        cursor = connection.cursor()
        rows: list[sqlite3.Row] = []

        if checkpoint > 0 and overlap_before > 0:
            cursor.execute(
                """
                SELECT id, role, content, metadata
                FROM conversations
                WHERE user_id = ? AND session_id = ? AND id <= ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, session_id, checkpoint, overlap_before),
            )
            rows.extend(reversed(cursor.fetchall()))

        cursor.execute(
            """
            SELECT id, role, content, metadata
            FROM conversations
            WHERE user_id = ? AND session_id = ? AND id > ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, session_id, checkpoint, limit),
        )
        rows.extend(reversed(cursor.fetchall()))
        connection.close()

        seen_ids: set[int] = set()
        messages: list[dict[str, Any]] = []
        for row in rows:
            row_id = int(row["id"])
            if row_id in seen_ids:
                continue
            seen_ids.add(row_id)
            msg = self._row_to_llm_message(row)
            if msg is not None:
                messages.append(msg)
        return messages

    @staticmethod
    def _row_to_llm_message(row: sqlite3.Row) -> dict[str, Any] | None:
        role = row["role"]
        content = row["content"] or ""
        metadata = json.loads(row["metadata"]) if row["metadata"] else None

        if role == "user":
            return {"role": "user", "content": content}
        if role == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": content}
            tool_calls = (metadata or {}).get("tool_calls")
            if tool_calls:
                msg["tool_calls"] = tool_calls
                if not content:
                    msg["content"] = None
            return msg
        if role == "tool":
            return {
                "role": "tool",
                "tool_call_id": (metadata or {}).get("tool_call_id", ""),
                "content": content,
            }
        return None

    async def get_user_recent_messages(
        self,
        user_id: str,
        session_id: str,
        limit: int,
        checkpoint: int = 0,
        overlap_before: int = 0,
    ) -> list[dict[str, Any]]:
        return await self.get_session_recent_messages(
            user_id, session_id, limit, checkpoint, overlap_before
        )

    async def get_session_messages(self, user_id: str, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._get_session_messages_sync, user_id, session_id, limit)

    def _get_session_messages_sync(self, user_id: str, session_id: str, limit: int) -> list[dict[str, Any]]:
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
        """
        SELECT id, role, content, timestamp, metadata
        FROM conversations
        WHERE user_id = ? AND session_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, session_id, limit),
        )
        rows = cursor.fetchall()
        connection.close()

        result: list[dict[str, Any]] = []
        for row in reversed(rows):
            entry: dict[str, Any] = {
                "id": row["id"],
                "role": row["role"],
                "content": row["content"],
                "timestamp": row["timestamp"],
            }
            if row["metadata"]:
                entry["metadata"] = json.loads(row["metadata"])
            result.append(entry)
        return result

    async def count_messages_after(
        self,
        user_id: str,
        session_id: str,
        after_id: int,
    ) -> int:
        return await asyncio.to_thread(
            self._count_messages_after_sync, user_id, session_id, after_id
        )

    def _count_messages_after_sync(
        self,
        user_id: str,
        session_id: str,
        after_id: int,
    ) -> int:
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM conversations
            WHERE user_id = ? AND session_id = ? AND id > ?
            """,
            (user_id, session_id, after_id),
        )
        row = cursor.fetchone()
        connection.close()
        return int(row["cnt"]) if row else 0

    async def get_max_message_id(self, user_id: str, session_id: str) -> int:
        return await asyncio.to_thread(
            self._get_max_message_id_sync, user_id, session_id
        )

    def _get_max_message_id_sync(self, user_id: str, session_id: str) -> int:
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT MAX(id) AS max_id
            FROM conversations
            WHERE user_id = ? AND session_id = ?
            """,
            (user_id, session_id),
        )
        row = cursor.fetchone()
        connection.close()
        if not row or row["max_id"] is None:
            return 0
        return int(row["max_id"])

    async def get_conversation_text(
        self,
        user_id: str,
        session_id: str,
        after_id: int,
        up_to_id: int,
    ) -> str:
        return await asyncio.to_thread(
            self._get_conversation_text_sync,
            user_id,
            session_id,
            after_id,
            up_to_id,
        )

    def _get_conversation_text_sync(
        self,
        user_id: str,
        session_id: str,
        after_id: int,
        up_to_id: int,
    ) -> str:
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT role, content, metadata
            FROM conversations
            WHERE user_id = ? AND session_id = ?
              AND id > ? AND id <= ?
            ORDER BY id ASC
            """,
            (user_id, session_id, after_id, up_to_id),
        )
        rows = cursor.fetchall()
        connection.close()

        role_labels = {
            "user": "用户",
            "assistant": "助手",
            "tool": "工具",
        }
        lines: list[str] = []
        for row in rows:
            role = role_labels.get(row["role"], row["role"])
            content = row["content"] or ""
            if row["role"] == "tool" and row["metadata"]:
                metadata = json.loads(row["metadata"])
                tool_name = metadata.get("tool_name")
                if tool_name:
                    role = f"工具({tool_name})"
            lines.append(f"{role}: {content}")
        return "\n".join(lines)