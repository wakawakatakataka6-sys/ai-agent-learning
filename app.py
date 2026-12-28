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
from agent import run_agent
from team import run_team
from planner import make_plan
from llm import usage_summary

app = FastAPI(title="AI 产品研发工作台 v2")
chunks = load_index()  # 启动时加载知识库索引


class AskRequest(BaseModel):
    question: str
    history: list = []


class ResearchRequest(BaseModel):
    question: str
    history: list = []


@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.get("/api/docs")
def list_docs():
    files = sorted(os.listdir("docs")) if os.path.isdir("docs") else []
    return {"docs": files, "chunks": len(chunks)}


@app.delete("/api/docs/{name}")
def delete_doc(name: str):
    global chunks
    path = os.path.join("docs", os.path.basename(name))
    if not os.path.isfile(path):
        raise HTTPException(404, "文档不存在")
    os.remove(path)
    chunks = build_index()
    return {"deleted": name, "chunks": len(chunks)}


class CheckinRequest(BaseModel):
    step: str
    note: str = ""


@app.post("/api/plan/image")
async def plan_image(file: UploadFile):
    from vision import recognize
    data = await file.read()
    mime = file.content_type or "image/png"
    return recognize(data, mime=mime)

@app.post("/api/drawing/parse")
async def drawing_parse(file: UploadFile):
    from drawing_parser import parse_pdf
    from dap_parser import classify_pages, build_constraints
    data = await file.read()
    dap_pages = [p for p in classify_pages(data) if p["is_dap"]]
    if dap_pages:
        r = build_constraints(data)
        return {"doc_type": "segment", "pages": len(classify_pages(data)),
                "dap_pages": dap_pages, "nodes": r["nodes"], "constraints": r["constraints"],
                "components": [], "parts": []}
    out = parse_pdf(data)
    out["doc_type"] = "subassembly"
    return out

@app.post("/api/component/extract")
async def component_extract(file: UploadFile, page: int = 4):
    try:
        from component_vision import extract_component
        return extract_component(await file.read(), page)
    except Exception as e:
        from fastapi import HTTPException
        raise HTTPException(500, f"{type(e).__name__}: {e}") 

@app.post("/api/component/extract_all")
async def component_extract_all(file: UploadFile):
    from component_vision import extract_component
    from drawing_parser import parse_pdf
    data = await file.read()
    parsed = parse_pdf(data)
    out = []
    for c in parsed["components"]:
        try:
            r = extract_component(data, c["page"])
            r["name"] = c["name"]
            if r.get("plan"):
                r["plan"]["title"] = c["name"]
                for j, p in enumerate(r["plan"]["parts"]):
                    p["label"] = c["name"].replace("BAM322P-", "") + "-" + (p.get("suffix") or str(j + 1))
        except Exception as e:
            r = {"name": c["name"], "page": c["page"], "error": str(e)}
        out.append(r)
    return {"components": out}

@app.post("/api/checkin")
def checkin(req: CheckinRequest):
    """作业打卡：记录每步完成情况，数据回流质量闭环"""
    from datetime import datetime
    with open("checkins.log", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} | {req.step} | {req.note}\n")
    return {"ok": True}


@app.post("/api/rebuild")
def rebuild():
    global chunks
    chunks = build_index()
    return {"chunks": len(chunks)}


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


@app.post("/api/agent/stream")
def agent_stream(req: ResearchRequest):
    """真 Agent：模型自己决定调工具，每一步实时推送"""
    events = queue.Queue()

    def work():
        try:
            answer = run_agent(req.question, chunks, progress=lambda msg: events.put({"type": "progress", "msg": msg}), history=req.history)
            events.put({"type": "done", "result": {"answer": answer}})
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


@app.post("/api/team/stream")
def team_stream(req: ResearchRequest):
    """船厂工艺多 Agent 团队：工艺/安全/质检并行审查，主管汇总"""
    events = queue.Queue()

    def work():
        try:
            result = run_team(req.question, chunks, progress=lambda msg: events.put({"type": "progress", "msg": msg}))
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


@app.post("/api/plan/stream")
def plan_stream(req: ResearchRequest):
    """参数化动画管线：模型填参数表，代码校验，合格后前端渲染动画"""
    events = queue.Queue()

    def work():
        try:
            plan, rounds = make_plan(req.question, progress=lambda msg: events.put({"type": "progress", "msg": msg}))
            events.put({"type": "done", "result": {"plan": plan, "rounds": rounds}})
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
    return {"chunks": len(chunks), "usage": usage_summary()}
