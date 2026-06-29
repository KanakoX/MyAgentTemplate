from dataclasses import dataclass
from typing import Any

from src.agent.runner import AgentRunner
from src.llm_providers import OpenAIProvider
from src.memory import MemoryStore, MemoryRefiner
from src.services import ChatService
from src.storage import ConversationStore
from src.tools import ALL_TOOLS, ToolRegistry, create_memory_tools


@dataclass
class AgentConfig:
    id: str
    name: str

    llm_api_key: str
    llm_base_url: str
    llm_model: str
    history_limit: int
    refine_threshold: int
    history_overlap: int = 10

    db_path: str = "./db"

class AgentInstance:
    def __init__(self, config: AgentConfig):
        self.config = config

        self.provider = OpenAIProvider(
            api_key=config.llm_api_key,
            base_url=config.llm_base_url,
            model=config.llm_model,
        )

        self.agent_runner = AgentRunner(provider=self.provider)

        self.conversation_store = ConversationStore(config.db_path)
        self.memory_store = MemoryStore(config.db_path)

        async def llm_complete(prompt: str) -> str:
            response = await self.provider.common(
                [{"role": "user", "content": prompt}],
            )
            return response.message.content or ""

        self.memory_refiner = MemoryRefiner(
            memory_store=self.memory_store,
            conversation_store=self.conversation_store,
            llm_complete=llm_complete,
            threshold=config.refine_threshold,
        )

        tools_registry = ToolRegistry()
        tools_registry.register_many(ALL_TOOLS)
        tools_registry.register_many(create_memory_tools(store=self.memory_store, refiner=self.memory_refiner))

        self.chat_service = ChatService(
            agent_runner=self.agent_runner,
            tools_registry=tools_registry,
            conversation_store=self.conversation_store,
            memory_store=self.memory_store,
            memory_refiner=self.memory_refiner,
            history_limit=config.history_limit,
            history_overlap=config.history_overlap,
        )

    def get_info(self) -> dict[str, Any]:
        return {
            "id": self.config.id,
            "name": self.config.name
        }