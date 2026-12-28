# RAG 知识库：文档切分 -> 向量化 -> 检索 -> 带出处回答
import os
import glob
import json
import sys

from llm import chat
from embedder import embed, cosine_similarity

INDEX_FILE = "index.json"

ANSWER_PROMPT = """你是一个知识库问答助手。根据提供的文档片段回答问题。要求：
1. 只使用片段里的信息，不要编造，片段里没有的就说文档中未提及
2. 每个关键结论后面标注来源编号，如 [1]、[2]
3. 回答简洁直接"""


def chunk_text(text, size=500, overlap=50):
    """把长文本切成小块，相邻块有重叠，避免关键信息被切断"""
    chunks = []
    start = 0
    while start < len(text):
        chunks.append(text[start:start + size])
        start += size - overlap
    return chunks


def read_pdf(filepath):
    """提取 PDF 全部文字"""
    from pypdf import PdfReader
    reader = PdfReader(filepath)
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def build_index():
    """读取 docs/ 和 reports/ 下所有文档（Markdown 和 PDF），切分并向量化"""
    files = glob.glob("docs/*.md") + glob.glob("docs/*.txt") + glob.glob("reports/*.md") + glob.glob("docs/*.pdf")
    chunks = []
    for filepath in files:
        if filepath.endswith(".pdf"):
            text = read_pdf(filepath)
        else:
            with open(filepath, encoding="utf-8") as f:
                text = f.read()
        for piece in chunk_text(text):
            if piece.strip():
                chunks.append({"source": filepath, "text": piece})
    print(f"共 {len(files)} 个文档，切成 {len(chunks)} 块，正在向量化...")
    vectors = embed([c["text"] for c in chunks])
    for chunk, vector in zip(chunks, vectors):
        chunk["vector"] = vector
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False)
    print(f"索引已保存到 {INDEX_FILE}")
    return chunks


def load_index():
    if os.path.exists(INDEX_FILE) and "--rebuild" not in sys.argv:
        with open(INDEX_FILE, encoding="utf-8") as f:
            return json.load(f)
    return build_index()


def retrieve(question, chunks, top_k=3):
    """把问题向量化，找最相关的 top_k 个文档块"""
    question_vector = embed([question])[0]
    # 混合检索：语义相似度 + 关键词命中加成（专有名词/数字更准）
    terms = [t for t in question.replace('？',' ').replace('?',' ').split() if len(t) >= 2]
    def score(c):
        s = cosine_similarity(question_vector, c["vector"])
        hits = sum(1 for t in terms if t in c["text"])
        return s + 0.05 * hits
    scored = [(score(c), c) for c in chunks]
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:top_k]


def answer_question(question, chunks, history=None):
    """网页版入口：检索 + 带出处回答，返回 (回答, 来源列表)"""
    results = retrieve(question, chunks, top_k=3)
    context = ""
    for i, (score, chunk) in enumerate(results, start=1):
        context += f"[{i}]（来源：{chunk['source']}）\n{chunk['text']}\n\n"
    messages = [{"role": "system", "content": ANSWER_PROMPT}]
    messages += (history or [])[-6:]
    messages.append({"role": "user", "content": f"文档片段：\n{context}\n问题：{question}"})
    sources = [{"score": round(s, 3), "source": c["source"]} for s, c in results]
    return chat(messages), sources


if __name__ == "__main__":
    chunks = load_index()
    print(f"知识库共 {len(chunks)} 块。输入问题，输入 q 退出。")

    while True:
        question = input("\n你想问什么？")
        if question.strip().lower() == "q":
            break

        results = retrieve(question, chunks)
        print("检索到的相关片段：")
        for i, (score, chunk) in enumerate(results, start=1):
            print(f"  [{i}] 相似度 {score:.3f}，来源 {chunk['source']}")

        context = ""
        for i, (score, chunk) in enumerate(results, start=1):
            context += f"[{i}]（来源：{chunk['source']}）\n{chunk['text']}\n\n"

        answer = chat([
            {"role": "system", "content": ANSWER_PROMPT},
            {"role": "user", "content": f"文档片段：\n{context}\n问题：{question}"},
        ])
        print("\n回答：")
        print(answer)
