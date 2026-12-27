# 研究 Agent v3：拆问题 -> 搜索 -> 读全文 -> 报告 -> 自评 -> 保存文件
import os
import json
import time
from datetime import datetime

from llm import chat
from splitter import split_question
from searcher import search_web
from reader import fetch_page

REPORT_PROMPT = """你是一个研究分析师。根据用户的问题和提供的搜索资料，
写一份结构清晰的中文研究报告。要求：
1. 每个关键结论后面标注来源编号，如 [1]、[2]
2. 只使用资料里有的信息，不要编造
3. 最后附上来源列表，列出编号和网址"""

EVAL_PROMPT = """你是一个严格的研究报告评审。用户会给你研究问题、子问题列表和报告。
请评估报告质量，只返回 JSON，不要其他文字，格式如下：
{"coverage": 0到10的分数, "citation": 0到10的分数, "depth": 0到10的分数,
 "missing": ["报告没答好的子问题或缺失内容"], "comment": "一句话总评"}
评分标准：coverage 看子问题是否都答了，citation 看来源标注是否充分可信，
depth 看内容是否有具体细节而非泛泛而谈。"""


def write_report(question, sources_text):
    """根据搜索资料生成带来源标注的报告"""
    return chat([
        {"role": "system", "content": REPORT_PROMPT},
        {"role": "user", "content": f"研究问题：{question}\n\n搜索资料：\n{sources_text}"},
    ])


def evaluate_report(question, sub_questions, report):
    """让 AI 评审自己的报告，返回评分字典"""
    sub_text = "\n".join(f"{i}. {s['question']}" for i, s in enumerate(sub_questions, 1))
    raw = chat([
        {"role": "system", "content": EVAL_PROMPT},
        {"role": "user", "content": f"研究问题：{question}\n\n子问题：\n{sub_text}\n\n报告：\n{report}"},
    ])
    return json.loads(raw)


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


def save_report(question, sub_questions, report, evaluation):
    """把报告和评估保存成 Markdown 文件，返回文件路径"""
    os.makedirs("reports", exist_ok=True)
    filename = datetime.now().strftime("reports/report-%Y%m%d-%H%M%S.md")
    sub_text = "\n".join(f"{i}. {s['question']}" for i, s in enumerate(sub_questions, 1))
    content = f"""# 研究报告

**问题**：{question}

## 子问题

{sub_text}

## 报告

{report}

## 自评

- 覆盖度：{evaluation['coverage']}/10
- 来源标注：{evaluation['citation']}/10
- 内容深度：{evaluation['depth']}/10
- 缺失：{'; '.join(evaluation['missing']) if evaluation['missing'] else '无'}
- 总评：{evaluation['comment']}
"""
    with open(filename, "w", encoding="utf-8") as f:
        f.write(content)
    return filename


if __name__ == "__main__":
    question = input("你想研究什么问题？")

    print("\n[1/5] 拆解问题...")
    sub_questions = split_question(question)
    for i, sub in enumerate(sub_questions, start=1):
        print(f"  {i}. {sub['question']}")

    print("\n[2/5] 逐个搜索...")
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

    print("\n[3/5] 读取网页全文...")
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

    print("\n[4/5] 生成报告...")
    report = write_report(question, sources_text)
    print("\n" + "=" * 60)
    print(report)

    print("\n[5/5] 自评报告质量...")
    evaluation = evaluate_report(question, sub_questions, report)
    print(f"  覆盖度：{evaluation['coverage']}/10")
    print(f"  来源标注：{evaluation['citation']}/10")
    print(f"  内容深度：{evaluation['depth']}/10")
    if evaluation["missing"]:
        print(f"  缺失：{'; '.join(evaluation['missing'])}")
    print(f"  总评：{evaluation['comment']}")

    filename = save_report(question, sub_questions, report, evaluation)
    print(f"\n报告已保存到 {filename}")
