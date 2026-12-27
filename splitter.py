# 问题拆解器：把大问题拆成子问题列表（研究 Agent 的第一步）
import os
import json
import time
from dotenv import load_dotenv
from openai import OpenAI, InternalServerError

load_dotenv()

client = OpenAI(
    api_key=os.getenv("GEMINI_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
)

# 系统提示词：给 AI 定角色和输出格式，要求只返回 JSON
SYSTEM_PROMPT = """你是一个研究规划助手。用户会给你一个研究问题，
请把它拆解成 3 到 5 个可以独立搜索求证的子问题。
子问题要覆盖技术选型、架构设计、工具与安全、记忆与状态、效果评估与成本这几个维度。
只返回 JSON，不要任何其他文字，格式如下：
{"sub_questions": ["子问题1", "子问题2", "子问题3"]}"""

question = input("你想研究什么问题？")

# 调用 API，遇到服务器忙（503）就等几秒重试，最多 3 次
response = None
for attempt in range(3):
    try:
        response = client.chat.completions.create(
            model="gemini-3.8-flash",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": question},
            ],
        )
        break
    except InternalServerError:
        print(f"服务器忙，第 {attempt + 1} 次重试中...")
        time.sleep(5)

if response is None:
    print("服务器一直忙，稍后再试。")
    raise SystemExit

# 把 AI 返回的 JSON 文本解析成 Python 数据
raw = response.choices[0].message.content
try:
    data = json.loads(raw)
    sub_questions = data["sub_questions"]
except (json.JSONDecodeError, KeyError):
    print("AI 返回的格式不对，原始内容是：")
    print(raw)
    raise SystemExit

print("\n拆解结果：")
for i, sub in enumerate(sub_questions, start=1):
    print(f"{i}. {sub}")

