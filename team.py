# 船厂工艺多 Agent 团队：工艺 / 安全 / 质检 三个角色并行审查，主管汇总
# 核心思想：单个 AI 容易自己说服自己；多个角色互相制衡，工业场景更可靠
from concurrent.futures import ThreadPoolExecutor, as_completed

from llm import chat
from rag import retrieve

ROLES = [
    {
        "name": "工艺工程师",
        "emoji": "🔧",
        "prompt": "你是船厂工艺工程师。根据参考资料，给出具体的施工步骤、焊接顺序和关键参数（如预热温度、层间温度）。只依据资料，资料没有的明确说未提及。简洁分条。",
    },
    {
        "name": "安全员",
        "emoji": "⛑️",
        "prompt": "你是船厂安全员。只关注安全风险：吊装、风速、警戒、防护、作业环境。根据参考资料列出这项作业的安全红线和注意事项。资料没有的安全项不要编造。简洁分条。",
    },
    {
        "name": "质检员",
        "emoji": "🔍",
        "prompt": "你是船厂质检员。只关注质量验收：检查要点、合格标准、常见缺陷（如裂纹、翘曲）及预防。根据参考资料列出验收时要查什么。资料没有的不要编造。简洁分条。",
    },
]


def _ask_role(role, question, context):
    return chat([
        {"role": "system", "content": role["prompt"]},
        {"role": "user", "content": f"参考资料：\n{context}\n\n作业问题：{question}"},
    ])


def run_team(question, chunks, progress=print):
    """三角色并行审查 -> 主管汇总成作业指导"""
    results = retrieve(question, chunks, top_k=4)
    context = "\n\n".join(
        f"[{i}]（来源：{c['source']}）\n{c['text']}" for i, (s, c) in enumerate(results, 1)
    )
    progress("📚 已检索知识库，三个角色开始并行审查...")
    opinions = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(_ask_role, role, question, context): role for role in ROLES}
        for future in as_completed(futures):
            role = futures[future]
            opinions[role["name"]] = future.result()
            progress(f"{role['emoji']} {role['name']} 审查完成")
    progress("⚔️ 交叉审查轮：三方互相挑错...")
    def _review(role):
        others = "\n\n".join(f"【{n}】\n{t}" for n, t in opinions.items() if n != role["name"])
        return chat([
            {"role": "system", "content": f"你是{role['name']}。审查另外两方的意见：指出与参考资料不符、遗漏或互相冲突之处。没问题就说无异议。简洁分条。"},
            {"role": "user", "content": f"参考资料：\n{context}\n\n{others}"},
        ])
    reviews = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(_review, role): role for role in ROLES}
        for future in as_completed(futures):
            role = futures[future]
            reviews[role["name"]] = future.result()
            progress(f"{role['emoji']} {role['name']} 交叉审查完成")
    progress("👔 主管汇总中...") 
    summary = chat([
        {"role": "system", "content": "你是船厂生产主管。把工艺、安全、质检三方意见汇总成一份工人能直接照着做的作业指导：先步骤、再安全红线、最后验收要点。如果三方意见有冲突或资料缺失，明确指出需要人工确认。"},
        {"role": "user", "content": f"作业问题：{question}\n\n" + "\n\n".join(
            f"【{name}】\n{text}" for name, text in opinions.items())
            + "\n\n交叉审查意见：\n" + "\n\n".join(f"【{n}审查】\n{t}" for n, t in reviews.items())},
    ])
    return {"opinions": opinions, "summary": summary}


if __name__ == "__main__":
    from rag import load_index
    chunks = load_index()
    question = input("作业问题：")
    result = run_team(question, chunks)
    for name, text in result["opinions"].items():
        print(f"\n===== {name} =====\n{text}")
    print(f"\n===== 主管汇总 =====\n{result['summary']}")
