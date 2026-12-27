# 问题拆解器：把大问题拆成子问题列表（研究 Agent 的第一步）
import json

from llm import chat

# 系统提示词：给 AI 定角色和输出格式，要求只返回 JSON
# 每个子问题附带英文搜索词，因为英文搜索结果质量更好
SYSTEM_PROMPT = """你是一个研究规划助手。用户会给你一个研究问题，
请把它拆解成 3 到 5 个可以独立搜索求证的子问题。
子问题要覆盖技术选型、架构设计、工具与安全、记忆与状态、效果评估与成本这几个维度。
只返回 JSON，不要任何其他文字，格式如下：
{"sub_questions": [{"question": "子问题1", "search_query": "english search keywords"}]}"""


def split_question(question):
    """把大问题拆成子问题列表，每项包含 question 和 search_query"""
    raw = chat([
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ])
    # 把 AI 返回的 JSON 文本解析成 Python 数据
    data = json.loads(raw)
    return data["sub_questions"]


if __name__ == "__main__":
    question = input("你想研究什么问题？")
    sub_questions = split_question(question)

    print("\n拆解结果：")
    for i, sub in enumerate(sub_questions, start=1):
        print(f"{i}. {sub['question']}")
        print(f"   搜索词：{sub['search_query']}")
