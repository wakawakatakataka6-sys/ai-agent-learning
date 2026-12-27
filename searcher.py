# 搜索工具：给 Agent 一双眼睛（免费搜索，不需要 API Key）
import time
from ddgs import DDGS
from ddgs.exceptions import DDGSException

# 依次尝试多个搜索引擎，一个没结果就换下一个
BACKENDS = ["bing", "brave", "duckduckgo", "mojeek", "yahoo"]


def _clean(results):
    """过滤掉链接无效的结果（如相对路径的跳转链接）"""
    return [r for r in results if r.get("href", "").startswith("http")]


def search_web(query, max_results=5):
    """搜索网页，返回结果列表，每条包含 title / href / body"""
    for backend in BACKENDS:
        try:
            with DDGS() as ddgs:
                results = ddgs.text(query, max_results=max_results, backend=backend)
            results = _clean(results)
            if results:
                return results
        except DDGSException:
            continue
        time.sleep(1)  # 换引擎前稍等，避免被限流
    return []


if __name__ == "__main__":
    query = input("你想搜索什么？")
    results = search_web(query)

    if not results:
        print("没有找到结果，换个关键词再试。")
    else:
        print(f"\n找到 {len(results)} 条结果：")
        for i, r in enumerate(results, start=1):
            print(f"\n{i}. {r['title']}")
            print(f"   {r['href']}")
            print(f"   {r['body'][:120]}...")
