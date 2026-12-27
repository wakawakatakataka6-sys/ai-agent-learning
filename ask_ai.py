# 第一次调用 AI API：向 Gemini 提问（免费额度）
import os
from dotenv import load_dotenv
from openai import OpenAI

# 从 .env 文件读取 API Key，绝不写死在代码里
load_dotenv()

client = OpenAI(
    api_key=os.getenv("GEMINI_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
)

question = input("你想问 AI 什么？")

response = client.chat.completions.create(
    model="gemini-3.8-flash",
    messages=[{"role": "user", "content": question}],
)

print("\nAI 的回答：")
print(response.choices[0].message.content)
