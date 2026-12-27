# 语音合成工具：把文字变成语音并播放（免费 Edge TTS）
import asyncio
import os
import edge_tts

VOICE = "zh-CN-XiaoxiaoNeural"  # 中文女声，其他可选：zh-CN-YunxiNeural 男声


async def _synthesize(text, filename):
    communicate = edge_tts.Communicate(text, VOICE)
    await communicate.save(filename)


def speak(text, filename="speech.mp3"):
    """把文字合成为语音文件并播放"""
    asyncio.run(_synthesize(text, filename))
    os.startfile(filename)  # 用默认播放器打开


if __name__ == "__main__":
    text = input("你想让 AI 说什么？")
    speak(text)
    print("已生成 speech.mp3 并开始播放")
