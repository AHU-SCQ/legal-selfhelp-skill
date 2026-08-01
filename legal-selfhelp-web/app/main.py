"""legal-selfhelp Web 服务入口:FastAPI + SSE 流式聊天 + 静态前端 + 证据整理。"""
from __future__ import annotations

import json
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import evidence
from .chat import prepare_chat
from .config import PROJECT_ROOT, Settings
from .llm import LLMError, stream_chat
from .statute import StatuteService

settings = Settings()
statute = StatuteService(settings)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1)


class EvidenceOrganizeRequest(BaseModel):
    session_id: str
    case_context: str = ""


class EvidenceDeleteRequest(BaseModel):
    session_id: str
    filename: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 后台预热法条索引,避免首个请求卡顿
    threading.Thread(target=statute.index, daemon=True).start()
    yield


app = FastAPI(title="法律自助助手 Web", version="1.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "provider": "mock" if settings.is_mock else settings.llm_provider,
        "model": settings.llm_model if not settings.is_mock else "mock",
        "skill_root": str(settings.skill_root),
        "statute_index": {"ready": statute.ready, "articles": statute.article_count},
    }


@app.get("/api/statute")
async def statute_api(query: str = "", top_k: int | None = None):
    if not query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")
    return statute.search_expanded(query, top_k=top_k or settings.statute_top_k)


@app.post("/api/chat")
async def chat(req: ChatRequest):
    history = [m.model_dump() for m in req.messages]
    messages, statute_block = prepare_chat(settings, statute, history)

    async def event_gen():
        if statute_block:
            yield "data: " + json.dumps({"statute_block": statute_block}, ensure_ascii=False) + "\n\n"
        try:
            async for delta in stream_chat(settings, messages):
                yield f"data: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
            yield 'data: {"done": true}\n\n'
        except LLMError as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------- 证据整理 ----------

@app.post("/api/evidence/upload")
async def evidence_upload(session_id: str = Form(...), file: UploadFile = File(...)):
    data = await file.read()
    try:
        info = evidence.save_upload(session_id, file.filename or "未命名", data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "file": info, "files": evidence.list_files(session_id)}


@app.get("/api/evidence/list")
async def evidence_list(session_id: str):
    return {"files": evidence.list_files(session_id)}


@app.post("/api/evidence/delete")
async def evidence_delete(req: EvidenceDeleteRequest):
    try:
        evidence.delete_file(req.session_id, req.filename)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "files": evidence.list_files(req.session_id)}


@app.post("/api/evidence/organize")
async def evidence_organize(req: EvidenceOrganizeRequest):
    try:
        return await evidence.organize(settings, req.session_id, req.case_context)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.get("/api/evidence/download")
async def evidence_download(session_id: str):
    try:
        zip_path = evidence.build_package(session_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return FileResponse(zip_path, filename=zip_path.name, media_type="application/zip")


@app.get("/")
async def index():
    return FileResponse(
        PROJECT_ROOT / "web" / "index.html",
        headers={"Cache-Control": "no-cache"},
    )


app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "web"), name="static")