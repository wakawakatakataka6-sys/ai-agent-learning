# 真 Agent：模型自己决定调用什么工具（Function Calling），而不是代码写死流程
import ast
import json
import operator
import os
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEMORY_FILE = os.path.join(BASE_DIR, "agent_memory.md")

def _safe_path(rel):
    p = os.path.normpath(os.path.join(BASE_DIR, rel))
    if not p.startswith(BASE_DIR) or os.path.basename(p) == ".env":
        raise ValueError("路径不允许（只能访问项目目录内、且不能碰 .env）")
    return p

def load_memory():
    try:
        with open(MEMORY_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""

from llm import chat_with_tools
from rag import retrieve
from searcher import search_web

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": "在本地知识库（焊接工艺文档、研究报告等）中检索相关内容。涉及焊接工艺、船厂规范、已上传文档的问题优先用这个。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "检索关键词或问题"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": "搜索互联网获取最新信息。知识库里没有的、或需要最新资讯的问题用这个。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "搜索关键词，英文效果更好"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "列出项目目录下的文件。",
            "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "相对路径，默认根目录"}}},
        },
    },
    {"type": "function", "function": {
            "name": "read_file",
            "description": "读取项目目录内的文本文件内容。",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        },
    },
    {"type": "function", "function": {
            "name": "write_file",
            "description": "把内容写入项目目录内的文件（覆盖）。写报告、笔记、代码时用。",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]},
        },
    },
    {"type": "function", "function": {
            "name": "calculate",
            "description": "计算数学表达式，如 5805*0.62。",
            "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
        },
    },
    {"type": "function", "function": {
            "name": "remember",
            "description": "把重要事实存入长期记忆，跨会话保留。用户透露偏好、项目决定时用。",
            "parameters": {"type": "object", "properties": {"fact": {"type": "string"}}, "required": ["fact"]},
        },
    },
    {"type": "function", "function": {
            "name": "save_skill",
            "description": "把成功完成任务的方法沉淀为技能文件，下次同类任务复用。",
            "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "content": {"type": "string"}}, "required": ["name", "content"]},
        },
    },
    {"type": "function", "function": {
            "name": "read_webpage",
            "description": "读取指定网址的网页全文。搜索结果不够详细时用。",
            "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
        },
    },
    {"type": "function", "function": {
            "name": "get_current_time",
            "description": "获取当前日期和时间。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

SYSTEM_PROMPT = """你是一个智能助手，可以使用工具来回答问题。
规则：
1. 先判断需要什么信息，自己决定调用哪个工具，可以多次调用
2. 焊接工艺、船厂规范类问题优先查本地知识库
3. 需要最新信息时搜索互联网
4. 基于工具返回的内容回答，标注信息来源，不要编造
5. 信息足够了就直接回答，不要无谓地反复调用工具"""


def run_agent(question, chunks, progress=print, max_steps=6, history=None):
    """Agent 主循环：模型决策 -> 执行工具 -> 结果喂回 -> 再决策，直到给出最终回答。history 是之前的对话轮次，支持围绕一个话题连续聊"""
    memory = load_memory()
    system = SYSTEM_PROMPT + (f"\n\n你的长期记忆：\n{memory}" if memory else "")
    skills_dir = os.path.join(BASE_DIR, "skills")
    if os.path.isdir(skills_dir):
        for fn in sorted(os.listdir(skills_dir))[:10]:
            try:
                with open(os.path.join(skills_dir, fn), encoding="utf-8") as f:
                    system += f"\n\n【技能 {fn}】\n{f.read()[:1500]}"
            except OSError:
                pass
    messages = [{"role": "system", "content": system}]
    for turn in (history or [])[-10:]:
        messages.append({"role": turn["role"], "content": turn["content"]})
    messages.append({"role": "user", "content": question})

    def execute_tool(name, args):
        if name == "search_knowledge_base":
            results = retrieve(args["query"], chunks, top_k=3)
            return "\n\n".join(
                f"[{i}]（来源：{c['source']}，相似度 {s:.3f}）\n{c['text']}"
                for i, (s, c) in enumerate(results, 1)
            )
        if name == "search_web":
            results = search_web(args["query"], max_results=5)
            if not results:
                return "没有搜到结果"
            return "\n\n".join(
                f"[{i}] {r['title']}\n{r['href']}\n{r['body']}"
                for i, r in enumerate(results, 1)
            )
        if name == "list_files":
            p = _safe_path(args.get("path") or ".")
            return "\n".join(sorted(os.listdir(p)))
        if name == "read_file":
            with open(_safe_path(args["path"]), encoding="utf-8", errors="ignore") as f:
                return f.read()[:8000]
        if name == "write_file":
            p = _safe_path(args["path"])
            os.makedirs(os.path.dirname(p) or BASE_DIR, exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(args["content"])
            return f"已写入 {args['path']}（{len(args['content'])} 字）"
        if name == "calculate":
            ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
                   ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg}
            def ev(node):
                if isinstance(node, ast.Constant): return node.value
                if isinstance(node, ast.BinOp): return ops[type(node.op)](ev(node.left), ev(node.right))
                if isinstance(node, ast.UnaryOp): return ops[type(node.op)](ev(node.operand))
                raise ValueError("不支持的表达式")
            return str(ev(ast.parse(args["expression"], mode="eval").body))
        if name == "save_skill":
            p = _safe_path(os.path.join("skills", args["name"] + ".md"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(args["content"])
            return f"技能已沉淀：skills/{args['name']}.md"
        if name == "remember":
            with open(MEMORY_FILE, "a", encoding="utf-8") as f:
                f.write(f"- {args['fact']}\n")
            return "已记入长期记忆"
        if name == "read_webpage":
            from reader import fetch_page
            return fetch_page(args["url"], max_chars=6000) or "读不到该网页全文"
        if name == "get_current_time":
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return f"未知工具：{name}"

    for step in range(1, max_steps + 1):
        message = chat_with_tools(messages, TOOLS)
        if not message.tool_calls:
            return message.content
        messages.append(message)
        for call in message.tool_calls:
            args = json.loads(call.function.arguments or "{}")
            progress(f"🛠️ 第 {step} 步：模型决定调用 {call.function.name}（{args}）")
            try:
                result = execute_tool(call.function.name, args)
            except Exception as e:
                result = f"工具执行失败：{e}"
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": result,
            })
    return "达到最大步数仍未完成，请换个问法试试。"


if __name__ == "__main__":
    from rag import load_index
    chunks = load_index()
    print(f"知识库共 {len(chunks)} 块。真 Agent 就绪，输入 q 退出。")
    while True:
        question = input("\n你想问什么？")
        if question.strip().lower() == "q":
            break
        print("\n回答：")
        print(run_agent(question, chunks))
