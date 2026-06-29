from dataclasses import dataclass
from typing import Any, Literal

MessageRole = Literal["system", "user", "assistant", "tool"]
MessageContent = str

@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {
                "name": self.name,
                "arguments": self.arguments,
            },
        }

@dataclass(slots=True)
class LLMMessage:
    role: MessageRole
    content: MessageContent = ""
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] | None = None
    reasoning_content: str | None = None
    reasoning_field: str = "reasoning_content"

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "role": self.role,
            "content": self.content,
        }

        if self.name:
            data["name"] = self.name
        if self.tool_call_id:
            data["tool_call_id"] = self.tool_call_id
        if self.tool_calls:
            data["tool_calls"] = [tool_call.to_dict() for tool_call in self.tool_calls]
        if self.role == "assistant" and self.reasoning_content:
            data[self.reasoning_field] = self.reasoning_content

        return data

@dataclass(slots=True)
class StreamEvent:
    type: str
    content: str | None = None
    index: int | None = None
    tool_call_id: str | None = None
    tool_call_name: str | None = None
    tool_call_arguments: str | None = None
    finish_reason: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[ToolCall] | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"type": self.type}
        if self.content is not None:
            data["content"] = self.content
        if self.index is not None:
            data["index"] = self.index
        if self.tool_call_id is not None:
            data["tool_call_id"] = self.tool_call_id
        if self.tool_call_name is not None:
            data["tool_call_name"] = self.tool_call_name
        if self.tool_call_arguments is not None:
            data["tool_call_arguments"] = self.tool_call_arguments
        if self.finish_reason is not None:
            data["finish_reason"] = self.finish_reason
        if self.reasoning_content is not None:
            data["reasoning_content"] = self.reasoning_content
        if self.tool_calls is not None:
            data["tool_calls"] = [tc.to_dict() for tc in self.tool_calls]
        return data

@dataclass(slots=True)
class LLMResponse:
    message: LLMMessage
    finish_reason: str | None = None

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.message.tool_calls)