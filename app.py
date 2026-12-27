# 网页版整合：研究 Agent + 知识库问答（可上传文档）+ 语音助手，一个页面全搞定
# 运行：py -m uvicorn app:app --port 8000，然后浏览器打开 http://127.0.0.1:8000
import json
import queue
import threading

import os
import shutil

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from rag import load_index, answer_question, build_index
from researcher import run_research

app = FastAPI(title="AI 产品研发工作台")
chunks = load_index()  # 启动时加载知识库索引


class AskRequest(BaseModel):
    question: str
    history: list = []


class ResearchRequest(BaseModel):
    question: str


@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.post("/api/ask")
def ask(req: AskRequest):
    """知识库问答（语音助手也走这个接口）"""
    answer, sources = answer_question(req.question, chunks, req.history)
    return {"answer": answer, "sources": sources}


@app.post("/api/research")
def research(req: ResearchRequest):
    """研究 Agent：拆解、搜索、读全文、报告、自评、反思补搜"""
    return run_research(req.question)


@app.post("/api/research/stream")
def research_stream(req: ResearchRequest):
    """研究进度实时推送（SSE）：每一步发一个事件，最后发完整结果"""
    events = queue.Queue()

    def work():
        try:
            result = run_research(req.question, progress=lambda msg: events.put({"type": "progress", "msg": msg}))
            events.put({"type": "done", "result": result})
        except Exception as e:
            events.put({"type": "error", "msg": str(e)})

    threading.Thread(target=work, daemon=True).start()

    def gen():
        while True:
            event = events.get()
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            if event["type"] in ("done", "error"):
                break

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/api/upload")
def upload(file: UploadFile = File(...)):
    """上传文档进知识库：保存到 docs/ 并重建索引"""
    global chunks
    name = os.path.basename(file.filename or "")
    if not name.lower().endswith((".pdf", ".md", ".txt")):
        raise HTTPException(400, "只支持 PDF、Markdown、TXT 文件")
    os.makedirs("docs", exist_ok=True)
    with open(os.path.join("docs", name), "wb") as f:
        shutil.copyfileobj(file.file, f)
    chunks = build_index()
    return {"filename": name, "chunks": len(chunks)}


@app.get("/api/status")
def status():
    return {"chunks": len(chunks)}
