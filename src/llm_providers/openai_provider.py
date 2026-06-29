from typing import Any, AsyncGenerator

from openai import AsyncOpenAI
from openai.types.chat.chat_completion_chunk import ChoiceDelta, ChoiceDeltaToolCall

from src.llm_providers import StreamEvent, ToolCall, LLMResponse, LLMMessage


class OpenAIProvider:
    def __init__(self, *, api_key: str, base_url: str, model: str) -> None:
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url
        )
        self._model = model

    async def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None
    ) -> AsyncGenerator[StreamEvent, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            kwargs["tools"] = tools

        response = await self._client.chat.completions.create(**kwargs)

        content_buffer = ""
        reasoning_buffer = ""
        tool_calls_buffer: dict[int, dict[str, str]] = {}

        async for chunk in response:
            if not chunk.choices:
                continue

            delta = chunk.choices[0].delta
            choice_finish = chunk.choices[0].finish_reason

            if delta.content:
                content_buffer += delta.content
                yield StreamEvent(type="content_delta", content=delta.content)

            reasoning = getattr(delta, "reasoning_content", None)
            if reasoning:
                reasoning_buffer += reasoning
                yield StreamEvent(type="reasoning_delta", reasoning_content=reasoning)

            if delta.tool_calls:
                for tc in delta.tool_calls:
                    tc: ChoiceDeltaToolCall
                    idx = tc.index
                    if idx not in tool_calls_buffer:
                        tool_calls_buffer[idx] = {"id": "", "name": "", "arguments": ""}
                    if tc.id:
                        tool_calls_buffer[idx]["id"] = tc.id
                    if tc.function:
                        if tc.function.name:
                            tool_calls_buffer[idx]["name"] += tc.function.name
                        if tc.function.arguments:
                            tool_calls_buffer[idx]["arguments"] += tc.function.arguments
                    event = StreamEvent(
                        type="tool_call_delta",
                        index=idx,
                        tool_call_id=tc.id or None,
                        tool_call_name=tc.function.name if tc.function else None,
                        tool_call_arguments=tc.function.arguments if tc.function else None,
                    )
                    yield event

            if choice_finish is not None:
                tool_calls: list[ToolCall] | None = None
                if tool_calls_buffer:
                    tool_calls = [
                        ToolCall(
                            id=tool_calls_buffer[i]["id"],
                            name=tool_calls_buffer[i]["name"],
                            arguments=tool_calls_buffer[i]["arguments"],
                        )
                        for i in sorted(tool_calls_buffer)
                    ]

                yield StreamEvent(
                    type="finish",
                    finish_reason=choice_finish,
                    content=content_buffer,
                    reasoning_content=reasoning_buffer or None,
                    tool_calls=tool_calls,
                )

    async def common(
            self,
            messages: list[dict[str, Any]],
            *,
            tools: list[dict[str, Any]] | None = None,
            temperature: float | None = None,
            max_tokens: int | None = None,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens

        response = await self._client.chat.completions.create(**kwargs)

        choice = response.choices[0]
        message = choice.message

        tool_calls: list[ToolCall] = []
        if message.tool_calls:
            for tc in message.tool_calls:
                tc: ChoiceDeltaToolCall
                tool_calls.append(
                    ToolCall(
                        id=tc.id,
                        name=tc.function.name,
                        arguments=tc.function.arguments,
                    )
                )

        return LLMResponse(
            message=LLMMessage(
                role="assistant",
                content=message.content or "",
                tool_calls=tool_calls or None,
                reasoning_content=getattr(message, "reasoning_content", None),
            ),
            finish_reason=choice.finish_reason,
        )