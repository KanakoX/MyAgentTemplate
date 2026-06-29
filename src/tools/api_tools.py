import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from src.tools.base import ToolDefinition

_DEFAULT_TIMEOUT = 30
_MAX_BODY_CHARS = 200_000
_ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


def _parse_response_body(raw: bytes, content_type: str) -> Any:
    text = raw.decode("utf-8", errors="replace")
    if len(text) > _MAX_BODY_CHARS:
        return {
            "truncated": True,
            "preview": text[:_MAX_BODY_CHARS],
            "totalChars": len(text),
        }

    lowered = content_type.lower()
    if "application/json" in lowered or text.strip().startswith(("{", "[")):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    return text


class CallApiTool(ToolDefinition):
    name = "call_api"
    description = (
        "发起 HTTP API 请求。支持 GET/POST/PUT/PATCH/DELETE，"
        "可设置 headers、query 查询参数与 body 请求体。"
    )

    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "完整请求 URL，如 https://api.example.com/v1/users",
                },
                "method": {
                    "type": "string",
                    "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"],
                    "description": "HTTP 方法，默认 GET",
                },
                "headers": {
                    "type": "object",
                    "description": '请求头，如 {"Authorization": "Bearer xxx", "Content-Type": "application/json"}',
                },
                "query": {
                    "type": "object",
                    "description": "URL 查询参数，如 {\"page\": 1, \"limit\": 20}",
                },
                "body": {
                    "type": "string",
                    "description": "请求体，通常为 JSON 字符串",
                },
                "timeout": {
                    "type": "number",
                    "description": "超时时间（秒），默认 30",
                },
            },
            "required": ["url"],
        }

    def execute(
        self,
        *,
        url: str,
        method: str = "GET",
        headers: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
        body: str = "",
        timeout: float = _DEFAULT_TIMEOUT,
        **_kwargs: Any,
    ) -> Any:
        if not url or not str(url).strip():
            return {"error": "url 不能为空"}

        http_method = str(method or "GET").upper()
        if http_method not in _ALLOWED_METHODS:
            return {"error": f"不支持的 HTTP 方法: {method}"}

        request_url = str(url).strip()
        if query:
            parsed = urllib.parse.urlparse(request_url)
            existing = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
            merged = existing + [(str(k), str(v)) for k, v in query.items()]
            request_url = urllib.parse.urlunparse(
                parsed._replace(query=urllib.parse.urlencode(merged)),
            )

        req_headers: dict[str, str] = {
            "User-Agent": "llm-agent-call_api/1.0",
            "Accept": "application/json, text/plain, */*",
        }
        if headers:
            for key, value in headers.items():
                if value is not None:
                    req_headers[str(key)] = str(value)

        payload: bytes | None = None
        if body:
            payload = body.encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        request = urllib.request.Request(
            request_url,
            data=payload,
            headers=req_headers,
            method=http_method,
        )

        try:
            with urllib.request.urlopen(request, timeout=max(float(timeout), 1.0)) as response:
                raw = response.read()
                content_type = response.headers.get("Content-Type", "")
                return {
                    "ok": True,
                    "statusCode": response.status,
                    "url": response.geturl(),
                    "headers": dict(response.headers),
                    "body": _parse_response_body(raw, content_type),
                }
        except urllib.error.HTTPError as e:
            raw = e.read()
            content_type = e.headers.get("Content-Type", "") if e.headers else ""
            return {
                "ok": False,
                "statusCode": e.code,
                "url": request_url,
                "error": e.reason,
                "body": _parse_response_body(raw, content_type),
            }
        except urllib.error.URLError as e:
            return {"ok": False, "url": request_url, "error": str(e.reason)}
        except Exception as e:
            return {"ok": False, "url": request_url, "error": str(e)}


API_TOOLS: list[ToolDefinition] = [
    CallApiTool(),
]
