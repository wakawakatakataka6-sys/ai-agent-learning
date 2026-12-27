# 语音助手 v2 实时对话：自动听（VAD）-> 识别 -> 流式回答 -> 分句播报
# 升级点：不用按回车、说完自动停、多轮记忆、边生成边播报、延迟计时
import asyncio
import queue
import re
import threading
import time

import edge_tts
import miniaudio
import numpy as np
import sounddevice as sd
import soundfile as sf

from listen import transcribe, SAMPLE_RATE
from rag import load_index, retrieve, ANSWER_PROMPT
from llm import chat_stream
from speak import VOICE

SILENCE_SECONDS = 0.8      # 说完后静默多久判定结束（太短会把思考停顿误判为说完）
MAX_RECORD_SECONDS = 30
RMS_THRESHOLD = 0.012      # 音量门槛，环境吵就调大


def record_until_silence():
    """持续监听：检测到说话开始录音，静默 SILENCE_SECONDS 后自动结束"""
    block = int(SAMPLE_RATE * 0.1)  # 每块 100ms
    frames, silent_blocks, started = [], 0, False
    print("\n🎤 在听，请说话……（说“退出”结束）")
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
        while True:
            data, _ = stream.read(block)
            rms = float(np.sqrt(np.mean(data ** 2)))
            if rms > RMS_THRESHOLD:
                if not started:
                    started = True
                    print("检测到说话，录音中……")
                frames.append(data.copy())
                silent_blocks = 0
            elif started:
                frames.append(data.copy())
                silent_blocks += 1
                if silent_blocks * 0.1 >= SILENCE_SECONDS:
                    break
            if started and len(frames) * 0.1 >= MAX_RECORD_SECONDS:
                break
    audio = np.concatenate(frames) if frames else np.zeros((1, 1), dtype="float32")
    sf.write("recording.wav", audio, SAMPLE_RATE)
    return "recording.wav"


# ---- 分句播报流水线：合成线程提前合成下一句，播放线程只管播，句间不停顿 ----
speech_queue = queue.Queue()   # 待合成的文本
audio_queue = queue.Queue()    # 已合成待播放的音频
first_audio_time = []
_seq = [0]


def enqueue_speech(text):
    _seq[0] += 1
    speech_queue.put((_seq[0], text))


def _synth_worker():
    while True:
        seq, text = speech_queue.get()
        try:
            filename = f"speech_part_{seq % 8}.mp3"
            asyncio.run(edge_tts.Communicate(text, VOICE, rate="+25%").save(filename))
            decoded = miniaudio.decode_file(filename)
            samples = np.frombuffer(decoded.samples, dtype=np.int16).astype(np.float32) / 32768.0
            if decoded.nchannels > 1:
                samples = samples.reshape(-1, decoded.nchannels)
            audio_queue.put((seq, samples, decoded.sample_rate))
        except Exception as e:
            print(f"（合成失败：{e}）")
            audio_queue.put((seq, np.zeros(1, dtype=np.float32), 24000))
        speech_queue.task_done()


def _play_worker():
    # 多个合成线程并行，播放时按序号重排，保证顺序不乱
    buffer, next_seq = {}, 1
    while True:
        seq, samples, rate = audio_queue.get()
        buffer[seq] = (samples, rate)
        while next_seq in buffer:
            samples, rate = buffer.pop(next_seq)
            if not first_audio_time:
                first_audio_time.append(time.time())
            sd.play(samples, rate)
            sd.wait()
            audio_queue.task_done()
            next_seq += 1


for _ in range(3):  # 3 个合成线程并行，下一句永远提前备好
    threading.Thread(target=_synth_worker, daemon=True).start()
threading.Thread(target=_play_worker, daemon=True).start()


def wait_speech_done():
    speech_queue.join()
    audio_queue.join()


def clean_for_speech(text):
    text = re.sub(r"\[\d+\]", "", text)
    text = text.replace("**", "").replace("#", "").replace("-", "")
    # 句号停顿太长，换成逗号让句子连着念，更流畅
    return text.replace("。", "，").replace("；", "，").strip(" ，")


def stream_answer(question, chunks, history):
    """流式生成回答：一边打印，一边按句送去播报。返回完整回答文本"""
    t_retrieve = time.time()
    results = retrieve(question, chunks, top_k=2)
    print(f"（检索耗时 {time.time() - t_retrieve:.1f} 秒）")
    context = ""
    for i, (score, chunk) in enumerate(results, start=1):
        context += f"[{i}]（来源：{chunk['source']}）\n{chunk['text']}\n\n"
    messages = [{"role": "system", "content": ANSWER_PROMPT + "\n回答口语化、简短，适合朗读，最多三句话。"}]
    messages += history[-6:]
    messages.append({"role": "user", "content": f"文档片段：\n{context}\n问题：{question}"})

    print("回答：", end="", flush=True)
    full, buffer = "", ""
    t_llm, first_token, sent_chunks = time.time(), None, 0
    for piece in chat_stream(messages):
        if first_token is None:
            first_token = time.time() - t_llm
        print(piece, end="", flush=True)
        full += piece
        buffer += piece
        # 攒满一句就送去播报；第一块在逗号处就切，越早出声越好
        while True:
            pattern = r"[。！？；，\n]" if sent_chunks == 0 and len(buffer) > 6 else r"[。！？；\n]"
            m = re.search(pattern, buffer)
            if not m:
                break
            sentence, buffer = buffer[:m.end()], buffer[m.end():]
            spoken = clean_for_speech(sentence)
            if spoken:
                enqueue_speech(spoken)
                sent_chunks += 1
    if first_token is not None:
        print(f"（模型首字延迟 {first_token:.1f} 秒）")
    if clean_for_speech(buffer):
        enqueue_speech(clean_for_speech(buffer))
    print()
    wait_speech_done()  # 等播报播完再听下一句，避免把自己的声音录进去
    return full


if __name__ == "__main__":
    chunks = load_index()
    history = []
    print(f"知识库共 {len(chunks)} 块。实时语音助手就绪，直接说话即可。")
    while True:
        filename = record_until_silence()
        t0 = time.time()
        question = transcribe(filename).strip()
        print(f"你问的是：{question}（识别耗时 {time.time() - t0:.1f} 秒）")
        if not question:
            continue
        # 退出指令容错：短句被听成同音词（最初/退处）也算退出
        if any(w in question for w in ("退出", "再见", "结束对话")) or question.strip("。？?!！ ") in ("最初", "退处", "退去"):
            enqueue_speech("好的，再见")
            wait_speech_done()
            break
        first_audio_time.clear()
        t1 = time.time()
        answer = stream_answer(question, chunks, history)
        if first_audio_time:
            print(f"（首句播报延迟 {first_audio_time[0] - t1:.1f} 秒）")
        history.append({"role": "user", "content": question})
        history.append({"role": "assistant", "content": answer})
