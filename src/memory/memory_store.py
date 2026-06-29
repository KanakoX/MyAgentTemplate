import asyncio
import os
import sqlite3
from datetime import datetime


from src.storage.agent_db import resolve_agent_db_path


class MemoryStore:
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
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            type TEXT NOT NULL,
            value TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(user_id, session_id, type, value)
        )
        """)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS refinement_checkpoints (
            user_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            last_refined_message_id INTEGER NOT NULL DEFAULT 0,
            refined_at TEXT
        )
        """)
        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_user_session_unique
            ON refinement_checkpoints (user_id, session_id)
        """)
        connection.commit()
        connection.close()

    @staticmethod
    def _normalize_session_id(session_id: str | None) -> str:
        return (session_id or "").strip()

    async def add(
        self,
        user_id: str,
        session_id: str,
        memory_type: str,
        value: str,
    ) -> None:
        await asyncio.to_thread(
            self._add_sync, user_id, session_id, memory_type, value
        )

    def _add_sync(
        self,
        user_id: str,
        session_id: str,
        memory_type: str,
        value: str,
    ) -> None:
        session_id = self._normalize_session_id(session_id)
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            INSERT OR IGNORE INTO memories
                (user_id, session_id, type, value, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, session_id, memory_type, value, datetime.now().isoformat()),
        )
        connection.commit()
        connection.close()

    async def remove(
        self,
        user_id: str,
        session_id: str,
        memory_type: str,
        value: str,
    ) -> None:
        await asyncio.to_thread(
            self._remove_sync, user_id, session_id, memory_type, value
        )

    def _remove_sync(
        self,
        user_id: str,
        session_id: str,
        memory_type: str,
        value: str,
    ) -> None:
        session_id = self._normalize_session_id(session_id)
        connection = self._get_connection()
        cursor = connection.cursor()
        if session_id:
            cursor.execute(
                """
                DELETE FROM memories
                WHERE user_id = ? AND session_id = ? AND type = ? AND value = ?
                """,
                (user_id, session_id, memory_type, value),
            )
        else:
            cursor.execute(
                """
                DELETE FROM memories
                WHERE user_id = ? AND type = ? AND value = ?
                """,
                (user_id, memory_type, value),
            )
        connection.commit()
        connection.close()

    async def set_summary(self, user_id: str, session_id: str, value: str) -> None:
        await asyncio.to_thread(self._set_summary_sync, user_id, session_id, value)

    def _set_summary_sync(self, user_id: str, session_id: str, value: str) -> None:
        session_id = self._normalize_session_id(session_id)
        connection = self._get_connection()
        cursor = connection.cursor()
        if session_id:
            cursor.execute(
                """
                DELETE FROM memories
                WHERE user_id = ? AND session_id = ? AND type = 'summary'
                """,
                (user_id, session_id),
            )
        else:
            cursor.execute(
                """
                DELETE FROM memories
                WHERE user_id = ? AND type = 'summary'
                """,
                (user_id,),
            )
        cursor.execute(
            """
            INSERT INTO memories (user_id, session_id, type, value, created_at)
            VALUES (?, ?, 'summary', ?, ?)
            """,
            (user_id, session_id, value, datetime.now().isoformat()),
        )
        connection.commit()
        connection.close()

    async def get_checkpoint(self, user_id: str, session_id: str) -> int:
        return await asyncio.to_thread(self._get_checkpoint_sync, user_id, session_id)

    def _get_checkpoint_sync(self, user_id: str, session_id: str) -> int:
        session_id = self._normalize_session_id(session_id)
        connection = self._get_connection()
        cursor = connection.cursor()
        if session_id:
            cursor.execute(
                """
                SELECT last_refined_message_id
                FROM refinement_checkpoints
                WHERE user_id = ? AND session_id = ?
                """,
                (user_id, session_id),
            )
        else:
            cursor.execute(
                """
                SELECT MAX(last_refined_message_id) AS last_refined_message_id
                FROM refinement_checkpoints
                WHERE user_id = ?
                """,
                (user_id,),
            )
        row = cursor.fetchone()
        connection.close()
        if not row or row["last_refined_message_id"] is None:
            return 0
        return int(row["last_refined_message_id"])

    async def set_checkpoint(
        self,
        user_id: str,
        session_id: str,
        message_id: int,
    ) -> None:
        await asyncio.to_thread(
            self._set_checkpoint_sync, user_id, session_id, message_id
        )

    def _set_checkpoint_sync(
        self,
        user_id: str,
        session_id: str,
        message_id: int,
    ) -> None:
        session_id = self._normalize_session_id(session_id)
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            INSERT INTO refinement_checkpoints
                (user_id, session_id, last_refined_message_id, refined_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, session_id) DO UPDATE SET
                last_refined_message_id = excluded.last_refined_message_id,
                refined_at = excluded.refined_at
            """,
            (user_id, session_id, message_id, datetime.now().isoformat()),
        )
        connection.commit()
        connection.close()

    async def get(
        self,
        user_id: str,
        session_id: str = "",
    ) -> list[dict[str, str]]:
        return await asyncio.to_thread(self._get_sync, user_id, session_id)

    def _get_sync(self, user_id: str, session_id: str = "") -> list[dict[str, str]]:
        session_id = self._normalize_session_id(session_id)
        connection = self._get_connection()
        cursor = connection.cursor()
        if session_id:
            cursor.execute(
                """
                SELECT session_id, type, value
                FROM memories
                WHERE user_id = ? AND session_id = ?
                ORDER BY type, value
                """,
                (user_id, session_id),
            )
        else:
            cursor.execute(
                """
                SELECT session_id, type, value
                FROM memories
                WHERE user_id = ?
                ORDER BY session_id, type, value
                """,
                (user_id,),
            )
        rows = cursor.fetchall()
        connection.close()
        return [
            {
                "session_id": row["session_id"],
                "type": row["type"],
                "value": row["value"],
            }
            for row in rows
        ]

    async def get_global_memories(self, user_id: str) -> list[dict[str, str]]:
        return await asyncio.to_thread(self._get_global_memories_sync, user_id)

    def _get_global_memories_sync(self, user_id: str) -> list[dict[str, str]]:
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT session_id, type, value
            FROM memories
            WHERE user_id = ? AND session_id = '' AND type != 'summary'
            ORDER BY type, value
            """,
            (user_id,),
        )
        rows = cursor.fetchall()
        connection.close()
        return [
            {
                "session_id": row["session_id"],
                "type": row["type"],
                "value": row["value"],
            }
            for row in rows
        ]

    async def get_session_summary(
        self,
        user_id: str,
        session_id: str,
    ) -> str | None:
        return await asyncio.to_thread(
            self._get_session_summary_sync, user_id, session_id
        )

    def _get_session_summary_sync(self, user_id: str, session_id: str) -> str | None:
        session_id = self._normalize_session_id(session_id)
        if not session_id:
            return None
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT value
            FROM memories
            WHERE user_id = ? AND session_id = ? AND type = 'summary'
            LIMIT 1
            """,
            (user_id, session_id),
        )
        row = cursor.fetchone()
        connection.close()
        return row["value"] if row else None

    async def list_memories(
        self,
        user_id: str,
        session_id: str = "",
    ) -> list[dict[str, str]]:
        """供 memory_list 使用：全局记忆 + 可选当前会话；summary 仅随 session_id 返回。"""
        session_id = self._normalize_session_id(session_id)
        if session_id:
            global_items = await self.get_global_memories(user_id)
            session_items = await self.get(user_id, session_id)
            return global_items + session_items
        all_items = await self.get(user_id, "")
        return [m for m in all_items if m["type"] != "summary"]

    async def format_memory_prompt(
        self,
        user_id: str,
        session_id: str = "",
    ) -> str | None:
        session_id = self._normalize_session_id(session_id)

        if session_id:
            global_items = await self.get_global_memories(user_id)
            session_items = await self.get(user_id, session_id)
            other_items = global_items + [
                m for m in session_items if m["type"] != "summary"
            ]
            summary = await self.get_session_summary(user_id, session_id)
        else:
            all_items = await self.get(user_id, "")
            other_items = [m for m in all_items if m["type"] != "summary"]
            summary_items = [
                m for m in all_items
                if m["type"] == "summary" and m["session_id"]
            ]
            summary = summary_items[0]["value"] if summary_items else None
            if summary_items and len(summary_items) > 1:
                summary = "\n".join(
                    f"[{m['session_id']}] {m['value']}" for m in summary_items
                )

        if not other_items and not summary:
            return None

        lines: list[str] = []
        if summary:
            lines.append(f"【会话总结】\n{summary}")

        grouped: dict[str, list[str]] = {}
        for item in other_items:
            label = item["value"]
            if not session_id and item["session_id"]:
                label = f"[{item['session_id']}] {label}"
            grouped.setdefault(item["type"], []).append(label)

        lines.extend(
            f"【{t}】{'、'.join(grouped[t])}" for t in sorted(grouped.keys())
        )

        return "以下是关于用户的长期记忆，请在回答时参考：{memory_text}".format(
            memory_text="\n".join(lines)
        )
