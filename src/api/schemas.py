from pydantic import BaseModel


class ChatRequest(BaseModel):
    message: str
    user_id: str = "0"
    session_id: str | None = "test"

class HistoryMessage(BaseModel):
    id: int
    role: str
    content: str
    timestamp: str
    metadata: dict | None = None

class HistoryResponse(BaseModel):
    session_id: str
    messages: list[HistoryMessage]