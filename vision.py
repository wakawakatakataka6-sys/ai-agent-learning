# 图纸图片识别 v1：视觉模型看图 -> 提取分段类型与参数 -> 模板生成动画
import base64
import json
import re

from llm import PROVIDERS, _record_usage
from openai import OpenAI
from planner import double_bottom_template, side_template, validate

PROMPT = """你是船厂工艺员。看这张船体分段图纸/图片，提取结构信息，只输出 JSON，不要解释：
{"type": "double_bottom 或 side 或 other", "length": 长米数, "width": 宽米数, "keels": 纵向龙骨根数, "ribs": 横向肋板道数, "parts": ["识别到的零件名"], "notes": "不确定之处"}
看不清的数字用 null，不要编造。"""

def recognize(image_bytes, mime="image/png", progress=print):
    provider = PROVIDERS[1]  # Gemini 支持视觉
    if not provider["api_key"]:
        raise RuntimeError("没有 Gemini Key，无法识别图纸")
    progress("👁️ 视觉模型识别图纸中...")
    client = OpenAI(api_key=provider["api_key"], base_url=provider["base_url"])
    b64 = base64.b64encode(image_bytes).decode()
    resp = client.chat.completions.create(model=provider["model"], messages=[{"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
    ]}])
    _record_usage(provider["name"], provider["model"], getattr(resp, "usage", None))
    text = resp.choices[0].message.content
    m = re.search(r"\{.*\}", text, re.S)
    info = json.loads(m.group(0)) if m else {}
    progress(f"🔍 识别结果：{json.dumps(info, ensure_ascii=False)}")
    if info.get("type") == "side":
        plan = side_template(length=float(info.get("length") or 8))
    else:
        plan = double_bottom_template(
            length=float(info.get("length") or 8), width=float(info.get("width") or 6),
            keels=min(int(info.get("keels") or 2), 3), ribs=min(int(info.get("ribs") or 3), 4))
    errors = validate(plan)
    progress("✅ 模板生成并校验通过" if not errors else f"⚠️ 校验提示：{';'.join(errors)}")
    from components import build_components, summary
    comps = build_components(plan)
    progress("🧱 构件模型：\n" + summary(comps))
    from constraints import auto_constraints, check
    cons = auto_constraints(plan["parts"])
    errors, warnings = check(plan["parts"], cons)
    return {"info": info, "plan": plan, "components": comps,
            "constraints": cons, "constraint_errors": errors}
