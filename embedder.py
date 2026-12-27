# 向量工具：把文本变成数字向量，意思相近的文本向量也相近
import os
import math
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    api_key=os.getenv("GEMINI_API_KEY"),
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
)


def embed(texts):
    """把一组文本变成向量列表"""
    response = client.embeddings.create(
        model="gemini-embedding-001",
        input=texts,
    )
    return [item.embedding for item in response.data]


def cosine_similarity(a, b):
    """余弦相似度：1 表示意思完全相同，0 表示毫不相关"""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    return dot / (norm_a * norm_b)


if __name__ == "__main__":
    sentences = [
        "焊接顺序会影响船体分段的变形控制",
        "装配焊接的先后次序关系到结构变形",
        "今天天气晴朗适合出门散步",
    ]
    vectors = embed(sentences)
    print(f"每条文本变成 {len(vectors[0])} 个数字的向量")
    print(f"第1句 vs 第2句相似度：{cosine_similarity(vectors[0], vectors[1]):.3f}")
    print(f"第1句 vs 第3句相似度：{cosine_similarity(vectors[0], vectors[2]):.3f}")
