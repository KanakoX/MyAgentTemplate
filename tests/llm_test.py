import asyncio
import os

from dotenv import load_dotenv

from src.llm_providers import OpenAIProvider, LLMMessage

load_dotenv()
provider = OpenAIProvider(
    api_key=os.getenv("API_KEY"),
    base_url=os.getenv("BASE_URL"),
    model=os.getenv("LLM_MODEL"),
)

messages = [LLMMessage("system", "测试AI").to_dict(),LLMMessage("user", "今天深圳天气如何，明天的呢").to_dict()]
tools = [{
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "获取当前深圳天气",
        "parameters": {
            "type": "object",
            "properties": {
                "is_predict": {
                    "type": "boolean",
                    "description": "是否开启天气预告",
                }
            },
            "required": ["is_predict"],
        },
    },
}]

async def stream_test():
    async for event in provider.stream(messages, tools=tools):
        print(event)
        pass

async def common_test():
    response = await provider.common(messages, tools=tools)
    print(response)

asyncio.run(common_test())