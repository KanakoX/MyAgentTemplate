import json
import os

from dotenv import load_dotenv
from fastapi import APIRouter
from starlette.responses import StreamingResponse

from src.agent import AgentConfig, AgentInstance
from src.api.schemas import ChatRequest, HistoryResponse

router = APIRouter(tags=["chat"])

load_dotenv()
agent_config = AgentConfig(
    id="DefaultAgent",
    name="DefaultAgent",
    llm_api_key=os.getenv("API_KEY"),
    llm_base_url=os.getenv("BASE_URL"),
    llm_model=os.getenv("LLM_MODEL"),
    history_limit=50,
    refine_threshold=50,
    history_overlap=10,
)
agent = AgentInstance(agent_config)

@router.get("/chat/history", response_model=HistoryResponse)
async def chat_history(
        user_id: str = "0",
        session_id: str = "test",
        limit: int = 50,
) -> HistoryResponse:

    messages = await agent.chat_service.get_history(
        user_id=user_id,
        session_id=session_id,
        limit=limit,
    )
    return HistoryResponse(session_id=session_id, messages=messages)

@router.post("/chat/stream")
async def chat_stream(req: ChatRequest) -> StreamingResponse:

    async def event_stream():
        async for event in agent.chat_service.stream_chat(req.message, user_id=req.user_id, session_id=req.session_id):
            yield f"data: {json.dumps(event.to_dict(), ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )