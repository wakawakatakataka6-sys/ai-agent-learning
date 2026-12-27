# 语音识别工具：录音并转成文字（本地 Whisper 模型，免费离线）
import sounddevice as sd
import soundfile as sf
from faster_whisper import WhisperModel

SAMPLE_RATE = 16000

# 加载模型：small 兼顾速度和中文准确率，第一次运行会自动下载
print("正在加载语音识别模型...")
model = WhisperModel("small", device="cpu", compute_type="int8")


def record(seconds=5, filename="recording.wav"):
    """用麦克风录音 seconds 秒，保存为 wav 文件"""
    print(f"开始录音，请说话（{seconds} 秒）...")
    audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1)
    sd.wait()
    sf.write(filename, audio, SAMPLE_RATE)
    print("录音结束")
    return filename


def transcribe(filename="recording.wav"):
    """把录音文件转成文字。直接传音频数组，绕开 av 解码的版本兼容问题"""
    audio, rate = sf.read(filename, dtype="float32")
    if audio.ndim > 1:
        audio = audio[:, 0]
    # beam_size=1 贪心解码，比默认 beam 5 快很多，短句准确率影响小
    segments, info = model.transcribe(audio, language="zh", beam_size=1, vad_filter=True, initial_prompt="以下是简体中文的焊接工艺问题。厚板焊接预热，层间温度，焊缝，板材翘曲，分段退焊，对接焊缝，角焊缝。退出。再见。")
    return "".join(segment.text for segment in segments)


if __name__ == "__main__":
    filename = record(5)
    text = transcribe(filename)
    print(f"识别结果：{text}")
