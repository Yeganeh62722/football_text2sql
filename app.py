from __future__ import annotations

import os
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine import FootballTextToSQL, ModelNotConfiguredError, ModelUnavailableError


BASE_DIR = Path(__file__).resolve().parent
engine = FootballTextToSQL(BASE_DIR)
recent_traces: deque[dict[str, Any]] = deque(maxlen=100)

app = FastAPI(
    title="Football Text-to-SQL",
    description="Read-only natural-language analytics over the supplied Iran Pro League database.",
    version="1.0.0",
)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(BASE_DIR / "templates" / "index.html")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "database": "read-only",
        "model_configured": engine.llm.enabled,
        "model": engine.llm.model,
        "max_result_rows": engine.max_rows,
    }


@app.post("/api/ask")
def ask(payload: AskRequest):
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be empty.")

    try:
        result = engine.run(question)
    except ModelNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ModelUnavailableError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    request_id = uuid.uuid4().hex[:12]
    result["request_id"] = request_id

    recent_traces.appendleft({
        "request_id": request_id,
        "question": question,
        "intent": result.get("intent"),
        "action": result.get("action"),
        "sql": result.get("sql"),
        "trace": result.get("trace"),
    })
    return result


@app.get("/api/traces")
def traces():
    return {"count": len(recent_traces), "traces": list(recent_traces)}
