# 语音助手 v1：说话 -> 识别 -> 查知识库 -> 语音回答
import re

from listen import record, transcribe
from rag import load_index, retrieve, ANSWER_PROMPT
from llm import chat
from speak import speak


def clean_for_speech(text):
    """去掉来源标注和 Markdown 符号，朗读时不念出来"""
    text = re.sub(r"\[\d+\]", "", text)
    text = text.replace("**", "").replace("#", "")
    return text.strip()


def answer_question(question, chunks):
    results = retrieve(question, chunks)
    context = ""
    for i, (score, chunk) in enumerate(results, start=1):
        print(f"  [{i}] 相似度 {score:.3f}，来源 {chunk['source']}")
        context += f"[{i}]（来源：{chunk['source']}）\n{chunk['text']}\n\n"
    return chat([
        {"role": "system", "content": ANSWER_PROMPT},
        {"role": "user", "content": f"文档片段：\n{context}\n问题：{question}"},
    ])


if __name__ == "__main__":
    chunks = load_index()
    print(f"知识库共 {len(chunks)} 块。语音助手就绪，按回车开始提问，输入 q 退出。")

    while True:
        cmd = input("\n按回车说话（q 退出）：")
        if cmd.strip().lower() == "q":
            break
        filename = record(6)
        question = transcribe(filename)
        print(f"你问的是：{question}")
        if not question.strip():
            print("没听清，再试一次")
            continue
        answer = answer_question(question, chunks)
        print(f"\n回答：{answer}")
        speak(clean_for_speech(answer))
        print("（等语音播完再按回车问下一个）")
