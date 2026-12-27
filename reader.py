# 网页阅读工具：抓取网页并提取正文（去掉导航、广告等噪音）
import trafilatura


def fetch_page(url, max_chars=3000):
    """读取网页正文，失败返回 None。max_chars 限制长度，控制 Token 成本。"""
    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return None
        text = trafilatura.extract(downloaded)
        if not text:
            return None
        return text[:max_chars]
    except Exception:
        return None


if __name__ == "__main__":
    url = input("你想读取哪个网址？")
    text = fetch_page(url)
    if text:
        print(f"\n成功提取 {len(text)} 字正文，前 500 字：")
        print(text[:500])
    else:
        print("读取失败，这个网站可能防抓取或需要登录。")
