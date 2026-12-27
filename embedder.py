# 向量工具：本地模型把文本变成向量，不走网络，检索从 2 秒降到毫秒级
import math

from fastembed import TextEmbedding

# 中文小模型，首次运行自动下载约 100MB，之后离线可用
_model = TextEmbedding(model_name="BAAI/bge-small-zh-v1.5")


def embed(texts):
    """把一组文本变成向量列表（本地计算）"""
    return [vec.tolist() for vec in _model.embed(texts)]


def cosine_similarity(a, b):
    """余弦相似度：1 表示意思完全相同，0 表示毫不相关"""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    return dot / (norm_a * norm_b)


if __name__ == "__main__":
    import time
    sentences = [
        "焊接顺序会影响船体分段的变形控制",
        "装配焊接的先后次序关系到结构变形",
        "今天天气晴朗适合出门散步",
    ]
    t0 = time.time()
    vectors = embed(sentences)
    print(f"每条文本变成 {len(vectors[0])} 个数字的向量，耗时 {time.time() - t0:.2f} 秒")
    print(f"第1句 vs 第2句相似度：{cosine_similarity(vectors[0], vectors[1]):.3f}")
    print(f"第1句 vs 第3句相似度：{cosine_similarity(vectors[0], vectors[2]):.3f}")
