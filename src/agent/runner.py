import json
from collections.abc import AsyncGenerator
from typing import Any

from src.llm_providers import OpenAIProvider, StreamEvent
from src.tools import ToolRegistry


class AgentRunner:
    def __init__(
        self,
        *,
        provider: OpenAIProvider,
        max_steps: int = 50,
        tool_registry: ToolRegistry | None = None,
    ) -> None:
        self._provider = provider
        self._max_steps = max_steps
        self._tool_registry = tool_registry

    async def run(
        self,
        messages: list[dict[str, Any]],
        tool_registry: ToolRegistry | None = None,
    ) -> AsyncGenerator[StreamEvent, None]:
        registry = tool_registry or self._tool_registry
        tools = registry.all_tools()

        for _ in range(self._max_steps):
            finish_event: StreamEvent | None = None
            async for event in self._provider.stream(messages, tools=tools):
                if event.type == "finish":
                    finish_event = event
                else:
                    yield event
            if finish_event is None:
                yield StreamEvent(type="error", content="未收到 finish 事件")
                return

            content = finish_event.content or ""
            tool_calls = finish_event.tool_calls

            yield StreamEvent(
                type="assistant_message",
                content=content,
                tool_calls=tool_calls,
            )

            if not tool_calls:
                return

            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": content or None,
                "tool_calls": [tc.to_dict() for tc in tool_calls],
            }
            messages.append(assistant_msg)

            for tc in tool_calls:
                yield StreamEvent(
                    type="tool_call",
                    tool_call_id=tc.id,
                    tool_call_name=tc.name,
                    tool_call_arguments=tc.arguments,
                )

                tool_result = await self._execute_tool_call(tc, registry)

                yield StreamEvent(
                    type="tool_result",
                    tool_call_id=tc.id,
                    tool_call_name=tc.name,
                    content=tool_result,
                )

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_result,
                })

        yield StreamEvent(type="error", content="达到最大轮次，Agent 终止")

    async def _execute_tool_call(self, tool_call, registry: ToolRegistry) -> str:
        try:
            args = json.loads(tool_call.arguments)
        except json.JSONDecodeError:
            return json.dumps(
                {"error": f"参数 JSON 解析失败: {tool_call.arguments}"},
                ensure_ascii=False,
            )
        if tool_call.name not in registry:
            return json.dumps(
                {"error": f"未知工具: {tool_call.name}"},
                ensure_ascii=False,
            )
        try:
            result = await registry.call(tool_call.name, **args)
        except Exception as e:
            result = {"error": str(e)}

        return json.dumps(result, ensure_ascii=False, default=str)
