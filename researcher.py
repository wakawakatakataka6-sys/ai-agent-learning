# 研究 Agent v4：拆问题 -> 搜索 -> 读全文 -> 报告 -> 自评 -> 反思补搜 -> 保存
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

REFLECT_PROMPT = """你是一个研究规划助手。报告评审指出了缺失内容，
请针对每个缺失点生成一个英文搜索词，用于补搜资料。
只返回 JSON，不要其他文字，格式如下：
{"search_queries": ["english search keywords 1", "english search keywords 2"]}"""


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


def plan_followup_searches(missing):
    """根据自评指出的缺失，生成补搜的英文搜索词"""
    raw = chat([
        {"role": "system", "content": REFLECT_PROMPT},
        {"role": "user", "content": "缺失内容：\n" + "\n".join(f"- {m}" for m in missing)},
    ])
    return json.loads(raw)["search_queries"]


def search_with_retry(query):
    """搜索一个问题，结果太少就等几秒重试一次"""
    results = search_web(query, max_results=3)
    if len(results) < 2:
        print("    结果太少，等 3 秒重试...")
        time.sleep(3)
        retry = search_web(query, max_results=3)
        if len(retry) > len(results):
            results = retry
    return results


def collect_sources(queries, sources, seen_urls, seen_titles, progress=print):
    """并行搜索一组搜索词，去重后追加到 sources，返回新增数量"""
    from concurrent.futures import ThreadPoolExecutor
    progress(f"🔍 并行搜索 {len(queries)} 个方向...")
    with ThreadPoolExecutor(max_workers=min(5, len(queries) or 1)) as pool:
        all_results = list(pool.map(search_with_retry, queries))
    added = 0
    for query, results in zip(queries, all_results):
        progress(f"　{query}：{len(results)} 条")
        for r in results:
            title_key = r["title"].strip().lower()[:60]
            if r["href"] not in seen_urls and title_key not in seen_titles:
                seen_urls.add(r["href"])
                seen_titles.add(title_key)
                sources.append(r)
                added += 1
    return added


def read_sources(sources, progress=print):
    """读取还没有正文的来源网页全文，读不到就用摘要兜底"""
    for s in sources:
        if "content" in s:
            continue
        full_text = fetch_page(s["href"], max_chars=2000)
        if full_text:
            s["content"] = full_text
            progress(f"📖 已读：{s['title'][:50]}")
        else:
            s["content"] = s["body"]
            progress(f"📄 用摘要：{s['title'][:50]}")


def sources_to_text(sources):
    """把资料编号拼成文本，喂给 AI 写报告"""
    text = ""
    for i, s in enumerate(sources, start=1):
        text += f"[{i}] {s['title']}\n{s['href']}\n{s['content']}\n\n"
    return text


def print_evaluation(evaluation, label):
    print(f"  {label}覆盖度：{evaluation['coverage']}/10，来源：{evaluation['citation']}/10，深度：{evaluation['depth']}/10")
    if evaluation["missing"]:
        print(f"  缺失：{'; '.join(evaluation['missing'])}")
    print(f"  总评：{evaluation['comment']}")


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


def run_research(question, progress=print):
    """网页版入口：跑完整研究流程，每一步通过 progress 实时推送"""
    progress("🧩 拆解问题...")
    sub_questions = split_question(question)
    for i, s in enumerate(sub_questions, 1):
        progress(f"　{i}. {s['question']}")
    sources, seen_urls, seen_titles = [], set(), set()
    collect_sources([s["search_query"] for s in sub_questions], sources, seen_urls, seen_titles, progress)
    progress(f"📚 共收集 {len(sources)} 条资料，开始读全文...")
    read_sources(sources, progress)
    progress("✍️ 生成报告...")
    report = write_report(question, sources_to_text(sources))
    progress("🧪 自评报告质量...")
    evaluation = evaluate_report(question, sub_questions, report)
    progress(f"　覆盖度 {evaluation['coverage']}/10，来源 {evaluation['citation']}/10，深度 {evaluation['depth']}/10")
    if evaluation["coverage"] < 8 and evaluation["missing"]:
        progress("🔁 覆盖度不够，反思补搜...")
        followup_queries = plan_followup_searches(evaluation["missing"])
        added = collect_sources(followup_queries, sources, seen_urls, seen_titles, progress)
        if added > 0:
            progress(f"📚 补搜新增 {added} 条，共 {len(sources)} 条，读全文并重写...")
            read_sources(sources, progress)
            report = write_report(question, sources_to_text(sources))
            evaluation = evaluate_report(question, sub_questions, report)
            progress(f"　补搜后覆盖度 {evaluation['coverage']}/10，来源 {evaluation['citation']}/10，深度 {evaluation['depth']}/10")
    filename = save_report(question, sub_questions, report, evaluation)
    return {
        "sub_questions": [s["question"] for s in sub_questions],
        "source_count": len(sources),
        "report": report,
        "evaluation": evaluation,
        "saved_to": filename,
    }


if __name__ == "__main__":
    question = input("你想研究什么问题？")

    print("\n[1/6] 拆解问题...")
    sub_questions = split_question(question)
    for i, sub in enumerate(sub_questions, start=1):
        print(f"  {i}. {sub['question']}")

    sources, seen_urls, seen_titles = [], set(), set()

    print("\n[2/6] 逐个搜索...")
    collect_sources([s["search_query"] for s in sub_questions], sources, seen_urls, seen_titles)
    print(f"  去重后共 {len(sources)} 条资料")

    print("\n[3/6] 读取网页全文...")
    read_sources(sources)

    print("\n[4/6] 生成报告...")
    report = write_report(question, sources_to_text(sources))

    print("\n[5/6] 自评报告质量...")
    evaluation = evaluate_report(question, sub_questions, report)
    print_evaluation(evaluation, "初版")

    # 反思补搜：覆盖度不够且有明确缺失时，针对缺失补搜一轮再重写
    if evaluation["coverage"] < 8 and evaluation["missing"]:
        print("\n[6/6] 反思补搜...")
        followup_queries = plan_followup_searches(evaluation["missing"])
        added = collect_sources(followup_queries, sources, seen_urls, seen_titles)
        print(f"  补搜新增 {added} 条资料，共 {len(sources)} 条")
        if added > 0:
            read_sources(sources)
            print("  根据全部资料重写报告...")
            report = write_report(question, sources_to_text(sources))
            evaluation = evaluate_report(question, sub_questions, report)
            print_evaluation(evaluation, "补搜后")
    else:
        print("\n[6/6] 覆盖度达标，无需补搜")

    print("\n" + "=" * 60)
    print(report)

    filename = save_report(question, sub_questions, report, evaluation)
    print(f"\n报告已保存到 {filename}")
