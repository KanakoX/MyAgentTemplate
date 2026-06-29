from collections.abc import AsyncGenerator
from typing import Any

from src.agent.runner import AgentRunner
from src.llm_providers import StreamEvent
from src.memory import MemoryStore, MemoryRefiner
from src.storage import ConversationStore
from src.tools import ToolRegistry


class ChatService:
    def __init__(
        self,
        *,
        agent_runner: AgentRunner,
        tools_registry: ToolRegistry | None = None,
        conversation_store: ConversationStore,
        memory_store: MemoryStore,
        memory_refiner: MemoryRefiner,
        history_limit: int,
        history_overlap: int = 10,
    ) -> None:
        self._agent_runner = agent_runner
        self._tools_registry = tools_registry
        self._conversation_store = conversation_store
        self._memory_store = memory_store
        self._memory_refiner = memory_refiner
        self._history_limit = history_limit
        self._history_overlap = history_overlap

    async def stream_chat(
        self,
        user_message: str,
        *,
        user_id: str,
        session_id: str
    ) -> AsyncGenerator[StreamEvent, None]:
        await self._conversation_store.save_message(
            user_id, session_id, "user", user_message
        )
        messages = await self._build_messages(user_id, session_id)

        async for event in self._agent_runner.run(
            messages,
            tool_registry=self._tools_registry,
        ):
            if event.type == "assistant_message":
                await self._save_assistant_message(user_id, session_id, event)
            if event.type == "tool_result":
                await self._save_tool_message(user_id, session_id, event)
            yield event

        self._memory_refiner.maybe_trigger_refinement(user_id, session_id)

        yield StreamEvent(type="done", content=session_id)

    async def _build_messages(
        self,
        user_id: str,
        session_id: str,
    ) -> list[dict[str, Any]]:
        system_info = f"当前用户 id：{user_id}，当前会话 id：{session_id}"
        system_prompt = (
            "你是一个专业的智能助手。用中文回答，回复不要使用Markdown格式。"
            "注意事项：1. 涉及私钥、转账、交易签名等敏感操作时，务必先向用户确认。"
            "2. 如果用户请求不明确，主动追问细节。"
            "使用Web3工具时，选择的RPC节点只有币安的主网https://bsc-rpc.publicnode.com"
            "和测试网https://bsc-testnet-rpc.publicnode.com，如果用户未提及主网还是测试网，需向用户确认。"
            "调用 memory_list / memory_add / memory_remove 时请自行传入上述 user_id 和 session_id；"
            "memory_list 查会话总结时必须传当前 session_id，留空只返回全局记忆不含各会话总结。"
            "memory_add / memory_remove 的 session_id 通常留空可修改全部记忆。"
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_info},
            {"role": "system", "content": system_prompt}
        ]
        memory_prompt = await self._memory_store.format_memory_prompt(user_id, session_id)
        if memory_prompt:
            messages.append({"role": "system", "content": memory_prompt})

        checkpoint = await self._memory_store.get_checkpoint(user_id, session_id)
        recent = await self._conversation_store.get_session_recent_messages(
            user_id,
            session_id,
            self._history_limit,
            checkpoint,
            self._history_overlap,
        )
        messages.extend(recent)

        return messages

    async def _save_assistant_message(self, user_id, session_id, event):
        content = event.content or ""
        metadata: dict[str, Any] | None = None
        if event.tool_calls:
            metadata = {"tool_calls": [tc.to_dict() for tc in event.tool_calls]}
        await self._conversation_store.save_message(
            user_id, session_id, "assistant", content, metadata,
        )

    async def _save_tool_message(self, user_id, session_id, event):
        await self._conversation_store.save_message(
            user_id,
            session_id,
            "tool",
            event.content or "",
            metadata={
                "tool_name": event.tool_call_name,
                "tool_call_id": event.tool_call_id,
            }
        )

    async def get_history(
            self,
            *,
            user_id: str,
            session_id: str,
            limit: int = 50,
    ) -> list[dict[str, Any]]:
        return await self._conversation_store.get_session_messages(
            user_id, session_id, limit,
        )
