from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from src.memory.memory_store import MemoryStore
from src.memory.prompts import REFINE_PROMPT
from src.storage.conversation_store import ConversationStore

logger = logging.getLogger(__name__)

LLMComplete = Callable[[str], Awaitable[str]]


class MemoryRefiner:
    def __init__(
        self,
        *,
        memory_store: MemoryStore,
        conversation_store: ConversationStore,
        llm_complete: LLMComplete,
        threshold: int = 50,
    ) -> None:
        self._memory_store = memory_store
        self._conversation_store = conversation_store
        self._llm_complete = llm_complete
        self._threshold = threshold
        self._locks: dict[str, asyncio.Lock] = {}
        self._background_tasks: set[asyncio.Task[None]] = set()

    async def should_refine(self, user_id: str, session_id: str) -> bool:
        checkpoint = await self._memory_store.get_checkpoint(user_id, session_id)
        count = await self._conversation_store.count_messages_after(
            user_id, session_id, checkpoint
        )
        return count >= self._threshold

    def maybe_trigger_refinement(self, user_id: str, session_id: str) -> None:
        task = asyncio.create_task(self._run_refinement_safe(user_id, session_id))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _run_refinement_safe(self, user_id: str, session_id: str) -> None:
        try:
            await self.run_refinement(user_id, session_id)
        except Exception:
            logger.exception(
                "Memory refinement failed for user=%s session=%s",
                user_id,
                session_id,
            )

    async def run_refinement(self, user_id: str, session_id: str) -> bool:
        lock = self._get_lock(user_id, session_id)
        if lock.locked():
            return False

        async with lock:
            checkpoint = await self._memory_store.get_checkpoint(user_id, session_id)
            boundary = await self._conversation_store.get_max_message_id(
                user_id, session_id
            )
            if boundary <= checkpoint:
                return False

            count = await self._conversation_store.count_messages_after(
                user_id, session_id, checkpoint
            )
            if count < self._threshold:
                return False

            conversation_text = await self._conversation_store.get_conversation_text(
                user_id, session_id, checkpoint, boundary
            )
            existing = await self._memory_store.get(user_id, session_id)
            ops = await self._call_llm_refine(conversation_text, existing)
            await self._apply_ops(user_id, session_id, ops)
            await self._memory_store.set_checkpoint(user_id, session_id, boundary)

            logger.info(
                "refinement done user=%s session=%s checkpoint=%s add=%d remove=%d summary=%s",
                user_id,
                session_id,
                boundary,
                len(ops.get("add", [])),
                len(ops.get("remove", [])),
                "yes" if ops.get("summary") else "no",
            )
            return True

    def _get_lock(self, user_id: str, session_id: str) -> asyncio.Lock:
        key = f"{user_id}:{session_id}"
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    async def _call_llm_refine(
        self,
        conversation_text: str,
        existing_memory: list[dict[str, str]],
    ) -> dict[str, Any]:
        summary_items = [m for m in existing_memory if m["type"] == "summary"]
        other_items = [m for m in existing_memory if m["type"] != "summary"]

        existing_text = (
            "\n".join(f'- {m["type"]}: {m["value"]}' for m in other_items)
            or "（无）"
        )
        previous_summary = summary_items[0]["value"] if summary_items else "（无）"

        prompt = (
            REFINE_PROMPT
            .replace("{existing_memory}", existing_text)
            .replace("{previous_summary}", previous_summary)
            .replace("{conversation}", conversation_text or "（无）")
        )

        content = (await self._llm_complete(prompt)).strip()

        if content.startswith("```"):
            lines = content.split("\n")
            lines = lines[1:-1]
            content = "\n".join(lines)

        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            logger.warning("refine LLM returned invalid JSON, falling back to empty ops")
            return {"add": [], "remove": [], "summary": ""}

        summary = data.get("summary")
        if not isinstance(summary, str):
            summary = ""

        return {
            "add": data.get("add") or [],
            "remove": data.get("remove") or [],
            "summary": summary.strip(),
        }

    async def _apply_ops(
        self,
        user_id: str,
        session_id: str,
        ops: dict[str, Any],
    ) -> None:
        for item in ops.get("add", []) or []:
            if not isinstance(item, dict):
                continue
            t = item.get("type")
            v = item.get("value")
            if t and v:
                await self._memory_store.add(user_id, session_id, t, v)

        for item in ops.get("remove", []) or []:
            if not isinstance(item, dict):
                continue
            t = item.get("type")
            v = item.get("value")
            if t and v:
                await self._memory_store.remove(user_id, session_id, t, v)

        summary = ops.get("summary")
        if isinstance(summary, str) and summary.strip():
            await self._memory_store.set_summary(user_id, session_id, summary.strip())
