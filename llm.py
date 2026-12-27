# 统一的模型调用层：优先用免费 Gemini，失败自动切 DeepSeek 兜底
import os
import time
from dotenv import load_dotenv
from openai import OpenAI, InternalServerError, APIConnectionError, RateLimitError

load_dotenv()

# 模型供应商列表：按顺序尝试，Key 没填的自动跳过
PROVIDERS = [
    {
        "name": "Gemini",
        "api_key": os.getenv("GEMINI_API_KEY"),
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.8-flash",
    },
    {
        "name": "DeepSeek",
        "api_key": os.getenv("DEEPSEEK_API_KEY"),
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-flash",
    },
]


def chat(messages):
    """调用大模型，返回回复文本。Gemini 失败自动切 DeepSeek。"""
    last_error = None
    for provider in PROVIDERS:
        if not provider["api_key"]:
            continue  # 没填 Key 的供应商跳过
        client = OpenAI(api_key=provider["api_key"], base_url=provider["base_url"])
        for attempt in range(3):
            try:
                response = client.chat.completions.create(
                    model=provider["model"],
                    messages=messages,
                )
                return response.choices[0].message.content
            except (InternalServerError, APIConnectionError, RateLimitError) as e:
                last_error = e
                print(f"{provider['name']} 服务器忙，第 {attempt + 1} 次重试中...")
                time.sleep(5)
        print(f"{provider['name']} 一直失败，切换到下一个供应商...")
    raise RuntimeError(f"所有模型都调用失败：{last_error}")
