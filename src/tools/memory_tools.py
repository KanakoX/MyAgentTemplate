from typing import Any

from src.memory import MemoryStore, MemoryRefiner
from src.tools import ToolDefinition


class MemoryListTool(ToolDefinition):
    name = "memory_list"
    description = (
        "查看用户的长期记忆列表。"
        "需传入 user_id；session_id 建议传当前会话 ID："
        "返回全局记忆（session_id 为空的项目）+ 该会话记忆（含【会话总结】）。"
        "session_id 留空时只返回全局与各会话的非 summary 记忆，不含任何会话总结。"
    )

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "用户 ID（从系统提示中获取）",
                },
                "session_id": {
                    "type": "string",
                    "description": "当前会话 ID（从系统提示获取）；查会话总结时必须传入",
                },
            },
            "required": ["user_id"],
        }

    async def execute(self, **kwargs: Any) -> Any:
        user_id = kwargs.get("user_id", "0")
        session_id = kwargs.get("session_id", "")
        items = await self._store.list_memories(user_id, session_id)
        if not items:
            return {"items": [], "message": "暂无记忆"}
        return {"items": items}

    def __init__(self, store: MemoryStore) -> None:
        self._store = store


class MemoryAddTool(ToolDefinition):
    name = "memory_add"
    description = (
        "向长期记忆库添加一条记录。"
        "类型：background/preference/goal/project/fact/followup/skill/interest。"
        "需传入 user_id；session_id 通常填当前会话 ID，留空表示用户级全局记忆。"
    )

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "description": "记忆类型：background/preference/goal/project/fact/followup/skill/interest",
                },
                "value": {
                    "type": "string",
                    "description": "记忆内容",
                },
                "user_id": {
                    "type": "string",
                    "description": "用户 ID（从系统提示中获取）",
                },
                "session_id": {
                    "type": "string",
                    "description": "会话 ID（从系统提示中获取）；留空表示用户级全局记忆",
                },
            },
            "required": ["type", "value", "user_id"],
        }

    async def execute(self, **kwargs: Any) -> Any:
        user_id = kwargs.get("user_id", "0")
        session_id = kwargs.get("session_id", "")
        t = kwargs.get("type", "")
        v = kwargs.get("value", "")
        if not t or not v:
            return {"error": "type 和 value 不能为空"}
        await self._store.add(user_id, session_id, t, v)
        return {"added": {"type": t, "value": v, "session_id": session_id or ""}}

    def __init__(self, store: MemoryStore) -> None:
        self._store = store


class MemoryRemoveTool(ToolDefinition):
    name = "memory_remove"
    description = (
        "从长期记忆库删除一条记录，type 与 value 需与 memory_list 返回完全一致。"
        "需传入 user_id；session_id 可选："
        "传入则只删该会话下的记录，留空则删除该用户所有会话中匹配的记录。"
    )

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "description": "要移除的记忆类型",
                },
                "value": {
                    "type": "string",
                    "description": "要移除的记忆内容（需完全匹配）",
                },
                "user_id": {
                    "type": "string",
                    "description": "用户 ID（从系统提示中获取）",
                },
                "session_id": {
                    "type": "string",
                    "description": "会话 ID（从系统提示中获取）；留空则删除所有会话中匹配的记录",
                },
            },
            "required": ["type", "value", "user_id"],
        }

    async def execute(self, **kwargs: Any) -> Any:
        user_id = kwargs.get("user_id", "0")
        session_id = kwargs.get("session_id", "")
        t = kwargs.get("type", "")
        v = kwargs.get("value", "")
        if not t or not v:
            return {"error": "type 和 value 不能为空"}
        await self._store.remove(user_id, session_id, t, v)
        return {"removed": {"type": t, "value": v, "session_id": session_id or ""}}

    def __init__(self, store: MemoryStore) -> None:
        self._store = store

class MemoryRefineTool(ToolDefinition):
    name = "memory_refine"
    description = "强制触发记忆精炼：分析当前对话历史，自动提取新记忆项、移除过时项、更新会话总结。通常在对话内容较多时使用，也可在用户要求时手动触发。"

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "string",
                    "description": "用户ID，默认为 0",
                },
                "session_id": {
                    "type": "string",
                    "description": "会话 ID（从系统提示中获取）；留空则删除所有会话中匹配的记录",
                },
            },
            "required": [],
        }

    async def execute(self, **kwargs: Any) -> Any:
        user_id = kwargs.get("user_id", "0")
        session_id = kwargs.get("session_id", "")
        result = await self._refiner.run_refinement(user_id, session_id)
        if not result:
            return {"message": "无需精炼（对话内容不足或正在精炼中）"}
        items = await self._store.list_memories(user_id, session_id)
        return {
            "refined": True,
            "current_memory": items,
        }

    def __init__(self, *, store: MemoryStore, refiner: MemoryRefiner) -> None:
        self._store = store
        self._refiner = refiner

def create_memory_tools(
    *,
    store: MemoryStore,
    refiner: MemoryRefiner
) -> list[ToolDefinition]:
    return [
        MemoryListTool(store),
        MemoryAddTool(store),
        MemoryRemoveTool(store),
        MemoryRefineTool(store=store, refiner=refiner)
    ]
