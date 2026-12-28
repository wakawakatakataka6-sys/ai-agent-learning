# 统一的模型调用层：优先用 DeepSeek（快、稳定），失败自动切 Gemini 兜底
import json
import os
import time
from datetime import datetime

USAGE_FILE = os.path.join(os.path.dirname(__file__), "usage.jsonl")

def _record_usage(provider_name, model, usage):
    if not usage:
        return
    try:
        with open(USAGE_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": datetime.now().isoformat(timespec="seconds"),
                "provider": provider_name, "model": model,
                "prompt_tokens": getattr(usage, "prompt_tokens", 0),
                "completion_tokens": getattr(usage, "completion_tokens", 0)},
                ensure_ascii=False) + "\n")
    except OSError:
        pass

def usage_summary():
    total_in = total_out = calls = 0
    try:
        with open(USAGE_FILE, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line); calls += 1
                total_in += d.get("prompt_tokens", 0); total_out += d.get("completion_tokens", 0)
    except OSError:
        pass
    return {"calls": calls, "prompt_tokens": total_in, "completion_tokens": total_out}
from dotenv import load_dotenv
from openai import OpenAI, InternalServerError, APIConnectionError, RateLimitError

load_dotenv()

MAX_ATTEMPTS = 2  # 每个模型最多试 2 次，不成功立刻换下一个，别让用户干等

# 模型供应商列表：按顺序尝试，Key 没填的自动跳过
PROVIDERS = [
    {
        "name": "DeepSeek",
        "api_key": os.getenv("DEEPSEEK_API_KEY"),
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-flash",
    },
    {
        "name": "Gemini",
        "api_key": os.getenv("GEMINI_API_KEY"),
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.8-flash",
    },
    {  # 本地模型（Ollama）：.env 里设 LOCAL_MODEL=qwen3:8b 后自动启用，离线零费用
        "name": "Local",
        "api_key": "ollama" if os.getenv("LOCAL_MODEL") else None,
        "base_url": "http://127.0.0.1:11434/v1",
        "model": os.getenv("LOCAL_MODEL", "qwen3:8b"),
    },
]


def chat(messages):
    """调用大模型，返回回复文本。每个模型最多试 2 次，失败自动切下一个。"""
    last_error = None
    for provider in PROVIDERS:
        if not provider["api_key"]:
            continue  # 没填 Key 的供应商跳过
        client = OpenAI(api_key=provider["api_key"], base_url=provider["base_url"])
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = client.chat.completions.create(
                    model=provider["model"],
                    messages=messages,
                )
                _record_usage(provider["name"], provider["model"], response.usage)
                return response.choices[0].message.content
            except RateLimitError as e:
                # 限流重试没用，立刻切下一个供应商，别让用户干等
                last_error = e
                print(f"{provider['name']} 限流，立即切换...")
                break
            except (InternalServerError, APIConnectionError) as e:
                last_error = e
                print(f"{provider['name']} 服务器忙，第 {attempt + 1} 次重试中...")
                time.sleep(3)
        print(f"{provider['name']} 一直失败，切换到下一个供应商...")
    raise RuntimeError(f"所有模型都调用失败：{last_error}")


def chat_with_tools(messages, tools):
    """带工具调用的大模型调用，返回完整的 message 对象（可能包含 tool_calls）。"""
    last_error = None
    for provider in PROVIDERS:
        if not provider["api_key"]:
            continue
        client = OpenAI(api_key=provider["api_key"], base_url=provider["base_url"])
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = client.chat.completions.create(
                    model=provider["model"],
                    messages=messages,
                    tools=tools,
                )
                _record_usage(provider["name"], provider["model"], response.usage)
                return response.choices[0].message
            except RateLimitError as e:
                last_error = e
                print(f"{provider['name']} 限流，立即切换...")
                break
            except (InternalServerError, APIConnectionError) as e:
                last_error = e
                print(f"{provider['name']} 服务器忙，第 {attempt + 1} 次重试中...")
                time.sleep(3)
        print(f"{provider['name']} 一直失败，切换到下一个供应商...")
    raise RuntimeError(f"所有模型都调用失败：{last_error}")


def chat_stream(messages):
    """流式调用大模型，逐段 yield 回复文本。首字出来前失败就切下一个供应商。"""
    last_error = None
    for provider in PROVIDERS:
        if not provider["api_key"]:
            continue
        client = OpenAI(api_key=provider["api_key"], base_url=provider["base_url"])
        for attempt in range(MAX_ATTEMPTS):
            try:
                stream = client.chat.completions.create(
                    model=provider["model"],
                    messages=messages,
                    stream=True,
                )
                got_any = False
                for chunk in stream:
                    if chunk.choices and chunk.choices[0].delta.content:
                        got_any = True
                        yield chunk.choices[0].delta.content
                if got_any:
                    return
                raise RuntimeError("空回复")
            except RateLimitError as e:
                last_error = e
                print(f"{provider['name']} 限流，立即切换...")
                break
            except (InternalServerError, APIConnectionError) as e:
                last_error = e
                print(f"{provider['name']} 服务器忙，第 {attempt + 1} 次重试中...")
                time.sleep(3)
        print(f"{provider['name']} 一直失败，切换到下一个供应商...")
    raise RuntimeError(f"所有模型都调用失败：{last_error}")
