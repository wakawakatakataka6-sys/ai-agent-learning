# 研究 Agent v2：拆问题 -> 搜索 -> 读网页全文 -> 生成带来源的报告
import time

from llm import chat
from splitter import split_question
from searcher import search_web
from reader import fetch_page

REPORT_PROMPT = """你是一个研究分析师。根据用户的问题和提供的搜索资料，
写一份结构清晰的中文研究报告。要求：
1. 每个关键结论后面标注来源编号，如 [1]、[2]
2. 只使用资料里有的信息，不要编造
3. 最后附上来源列表，列出编号和网址"""


def write_report(question, sources_text):
    """根据搜索资料生成带来源标注的报告"""
    return chat([
        {"role": "system", "content": REPORT_PROMPT},
        {"role": "user", "content": f"研究问题：{question}\n\n搜索资料：\n{sources_text}"},
    ])


def search_with_retry(query):
    """搜索一个子问题，结果太少就等几秒重试一次"""
    results = search_web(query, max_results=3)
    if len(results) < 2:
        print("    结果太少，等 3 秒重试...")
        time.sleep(3)
        retry = search_web(query, max_results=3)
        if len(retry) > len(results):
            results = retry
    return results


if __name__ == "__main__":
    question = input("你想研究什么问题？")

    print("\n[1/4] 拆解问题...")
    sub_questions = split_question(question)
    for i, sub in enumerate(sub_questions, start=1):
        print(f"  {i}. {sub['question']}")

    print("\n[2/4] 逐个搜索...")
    sources = []
    seen_urls = set()
    seen_titles = set()
    for sub in sub_questions:
        print(f"  搜索：{sub['search_query']}")
        results = search_with_retry(sub["search_query"])
        print(f"    得到 {len(results)} 条")
        for r in results:
            # 按链接和标题去重，避免同一篇文章重复出现
            title_key = r["title"].strip().lower()[:60]
            if r["href"] not in seen_urls and title_key not in seen_titles:
                seen_urls.add(r["href"])
                seen_titles.add(title_key)
                sources.append(r)
        time.sleep(2)  # 别搜太快，避免被限流

    print(f"  去重后共 {len(sources)} 条资料")

    print("\n[3/4] 读取网页全文...")
    for s in sources:
        full_text = fetch_page(s["href"], max_chars=2000)
        if full_text:
            s["content"] = full_text
            print(f"  已读：{s['title'][:50]}（{len(full_text)} 字）")
        else:
            s["content"] = s["body"]  # 读不到全文就用搜索摘要兜底
            print(f"  读不到全文，用摘要：{s['title'][:50]}")

    # 把资料编号拼成文本，喂给 AI 写报告
    sources_text = ""
    for i, s in enumerate(sources, start=1):
        sources_text += f"[{i}] {s['title']}\n{s['href']}\n{s['content']}\n\n"

    print("\n[4/4] 生成报告...")
    report = write_report(question, sources_text)
    print("\n" + "=" * 60)
    print(report)
