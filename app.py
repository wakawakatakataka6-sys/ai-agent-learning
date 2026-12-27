# 网页版整合：研究 Agent + 知识库问答 + 语音助手，一个页面全搞定
# 运行：py -m uvicorn app:app --port 8000，然后浏览器打开 http://127.0.0.1:8000
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from rag import load_index, answer_question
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


@app.get("/api/status")
def status():
    return {"chunks": len(chunks)}
