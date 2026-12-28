# 参数化动画管线：模型只填参数表（JSON），代码负责校验和渲染
# 脚手架思想：弱模型填表 + 代码校验打回重填 + 确定性渲染 = 合格交付
import json
import re

from llm import chat

EXAMPLE = {
    "title": "示意分段",
    "parts": [
        {"id": "bottom", "name": "底板", "size": [6, 4, 0.2], "position": [0, 0, 0], "color": "#5b8def"},
        {"id": "keel", "name": "纵向龙骨", "size": [6, 0.2, 1], "position": [0, 0, 0.6], "color": "#f2a541"},
    ],
    "steps": [
        {"part_id": "bottom", "action": "底板拼板定位", "weld": "拼板焊缝，先焊收缩量大的", "note": "检查平整度"},
        {"part_id": "keel", "action": "龙骨吊装就位", "weld": "与底板角焊缝，分段退焊控变形", "note": "厚板预热 75~150℃"},
    ],
}

SYSTEM = f"""你是船厂分段装配规划员。把用户描述的分段拆成零件参数表，只输出 JSON，不要任何解释文字。
格式示例（坐标单位米，position 是零件中心，size 是长宽高）：
{json.dumps(EXAMPLE, ensure_ascii=False)}
坐标系：X=船长方向，Y=船宽方向，Z=高度方向，原点在分段中心地面。
规则：
1. 零件 5~9 个，id 用英文小写，互不重复；用户点名的每个构件必须独立成件，禁止合并（如甲板边板不能并入舷侧板）
2. size 三个数字都大于 0，板厚用 0.1~0.3
3. 底板水平放置（Z 尺寸=板厚），底面贴地：position 的 Z = 板厚/2
4. 纵向构件（龙骨、纵桁）沿 X 方向长、Y 方向薄；横向构件（肋板、横梁）沿 Y 方向长、X 方向薄
5. 竖直板件（龙骨、肋板、舷侧板）的下边缘必须落在底板上表面：position 的 Z = 底板厚 + 自身高度/2
6. 舷侧板在 Y 方向最外侧两边，左右对称；所有骨架（龙骨、肋板）与舷侧板等高，顶部齐平；甲板水平放置盖在顶部，甲板边板是贴着舷侧的窄条（Y 宽不超过底板宽的 40%），不是整块盖板；任何零件不得高出甲板下表面
7. 零件之间只能贴合接触，不能大体积互相穿插，也不能悬空；所有零件的平面范围必须落在底板范围之内
8. steps 与零件一一对应，按装配焊接顺序排列，每步写清焊缝和工艺要点"""


def _box(p):
    return [(p["position"][i] - p["size"][i] / 2, p["position"][i] + p["size"][i] / 2) for i in range(3)]


def validate_geometry(parts):
    """几何装配校验：查穿插、悬空、朝向、层位——格式对不等于装配对"""
    errors = []
    boxes = {p["id"]: _box(p) for p in parts if all(k in p for k in ("id", "size", "position"))}
    # 1. 大体积穿插：三个方向重叠都超过 0.35 米 = 零件互相穿过
    items = list(boxes.items())
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            (id_a, a), (id_b, b) = items[i], items[j]
            overlaps = [min(a[k][1], b[k][1]) - max(a[k][0], b[k][0]) for k in range(3)]
            if all(o > 0.35 for o in overlaps):
                errors.append(f"零件 {id_a} 与 {id_b} 大体积穿插（重叠 {[round(o,2) for o in overlaps]}），应贴合接触")
    # 2. 悬空：除最低零件外，每个零件必须与另一个零件接触（间隙<=0.06）
    lowest = min(boxes, key=lambda pid: boxes[pid][2][0])
    for pid, box in boxes.items():
        if pid == lowest:
            continue
        touching = False
        for oid, obox in boxes.items():
            if oid == pid:
                continue
            gaps = [max(box[k][0] - obox[k][1], obox[k][0] - box[k][1]) for k in range(3)]
            if all(g <= 0.06 for g in gaps):
                touching = True
                break
        if not touching:
            errors.append(f"零件 {pid} 悬空，没有与任何零件接触")
    # 3. 朝向与层位：按名称查
    for p in parts:
        if p["id"] not in boxes:
            continue
        sx, sy, sz = p["size"]
        name = p.get("name", "")
        if ("龙骨" in name or "纵" in name) and not (sx > sy and sy <= 0.35):
            errors.append(f"{name} 是纵向构件，应沿 X 长、Y 薄（当前 size={p['size']}）")
        if ("肋" in name or "横" in name) and not (sy > sx and sx <= 0.35):
            errors.append(f"{name} 是横向构件，应沿 Y 长、X 薄（当前 size={p['size']}）")
        if "舷侧" in name and not (sy <= 0.35 and sz > 0.5):
            errors.append(f"{name} 应竖直立在两侧，Y 薄、Z 高（当前 size={p['size']}）")
        if "甲板" in name and sz > 0.35:
            errors.append(f"{name} 应水平放置，Z 是板厚（当前 size={p['size']}）")
        if "底板" in name and sz > 0.35:
            errors.append(f"{name} 应水平放置，Z 是板厚（当前 size={p['size']}）")
    # 4. 甲板封顶：骨架和舷侧板顶部不得高出甲板下表面；甲板边板是窄条不是整块盖板
    decks = [p for p in parts if "甲板" in p.get("name", "") and p["id"] in boxes]
    bottoms = [p for p in parts if "底板" in p.get("name", "") and p["id"] in boxes]
    if decks:
        deck_bottom = min(boxes[d["id"]][2][0] for d in decks)
        for p in parts:
            if p["id"] in boxes and "甲板" not in p.get("name", ""):
                top = boxes[p["id"]][2][1]
                if top > deck_bottom + 0.06:
                    errors.append(f"{p.get('name', p['id'])} 顶部高出甲板下表面（{top:.2f} > {deck_bottom:.2f}），骨架高度应与舷侧板齐平并顶住甲板")
        if bottoms:
            width = bottoms[0]["size"][1]
            for d in decks:
                if "边板" in d.get("name", "") and d["size"][1] > width * 0.45:
                    errors.append(f"{d['name']} 是甲板边缘的窄条，Y 宽度不应超过底板宽的 45%（当前 {d['size'][1]}，底板宽 {width}）")
    # 5. 包容：所有零件的平面范围必须落在底板范围内（舷侧板贴边可以齐平）
    if bottoms:
        bb = boxes[bottoms[0]["id"]]
        for p in parts:
            if p["id"] in boxes and p["id"] != bottoms[0]["id"]:
                box = boxes[p["id"]]
                if box[0][0] < bb[0][0] - 0.06 or box[0][1] > bb[0][1] + 0.06 or box[1][0] < bb[1][0] - 0.06 or box[1][1] > bb[1][1] + 0.06:
                    errors.append(f"{p.get('name', p['id'])} 超出底板范围（X {box[0][0]:.2f}~{box[0][1]:.2f}，Y {box[1][0]:.2f}~{box[1][1]:.2f}；底板 X {bb[0][0]:.2f}~{bb[0][1]:.2f}，Y {bb[1][0]:.2f}~{bb[1][1]:.2f}）")
    return errors


def validate(plan):
    """代码校验：返回错误列表，空列表 = 合格"""
    errors = []
    parts = plan.get("parts")
    steps = plan.get("steps")
    if not isinstance(parts, list) or not (3 <= len(parts) <= 10):
        return ["parts 必须是 3~10 个零件的列表"]
    ids = []
    for p in parts:
        if not all(k in p for k in ("id", "name", "size", "position")):
            errors.append(f"零件缺字段：{p}")
            continue
        ids.append(p["id"])
        if len(p["size"]) != 3 or any(not isinstance(v, (int, float)) or v <= 0 for v in p["size"]):
            errors.append(f"零件 {p['id']} 的 size 必须是 3 个正数")
        if len(p["position"]) != 3 or any(not isinstance(v, (int, float)) for v in p["position"]):
            errors.append(f"零件 {p['id']} 的 position 必须是 3 个数字")
    if len(ids) != len(set(ids)):
        errors.append("零件 id 有重复")
    errors += validate_geometry(parts)
    if not isinstance(steps, list):
        errors.append("steps 必须是列表")
    else:
        step_ids = [s.get("part_id") for s in steps]
        if sorted(step_ids) != sorted(ids):
            errors.append(f"steps 必须与零件一一对应，零件是 {ids}，步骤是 {step_ids}")
    return errors


def double_bottom_template(length=8.0, width=6.0, height=1.2, plate=0.2, keels=2, ribs=3):
    """双层底分段骨架模板：坐标由结构公式计算，几何正确性由数学保证。
    模型只需给参数（长宽高、龙骨数、肋板数），不可能把龙骨装到底板外。"""
    parts, steps = [], []
    def add(pid, name, size, pos, color, action, weld, note):
        parts.append({"id": pid, "name": name, "size": size, "position": pos, "color": color})
        steps.append({"part_id": pid, "action": action, "weld": weld, "note": note})
    add("bottom", "底板", [length, width, plate], [0, 0, plate / 2], "#5b8def",
        "底板拼板定位", "拼板对接焊缝，先焊收缩量大的", "检查平整度与对角线")
    frame_z = plate + height / 2
    for i in range(keels):
        y = -width / 2 + width * (i + 1) / (keels + 1)
        add(f"keel{i+1}", f"纵向龙骨{i+1}", [length - 0.4, plate, height], [0, round(y, 3), frame_z], "#f2a541",
            f"纵向龙骨{i+1}吊装就位", "与底板角焊缝，分段退焊控变形", "厚板预热 75~150℃")
    for i in range(ribs):
        x = -length / 2 + length * (i + 1) / (ribs + 1)
        add(f"rib{i+1}", f"横向肋板{i+1}", [plate, width - 0.4, height], [round(x, 3), 0, frame_z], "#e05b5b",
            f"横向肋板{i+1}吊装就位", "与底板、龙骨角焊缝，对称施焊", "检查垂直度")
    for side, sign in (("left", -1), ("right", 1)):
        y = sign * (width / 2 - plate / 2)
        add(f"side_{side}", "左舷侧板" if sign < 0 else "右舷侧板",
            [length, plate, height], [0, round(y, 3), frame_z], "#4caf7d",
            "舷侧板吊装合拢", "与底板、肋板角焊缝", "左右对称焊接防扭曲")
    for side, sign in (("left", -1), ("right", 1)):
        deck_y = sign * (width / 2 - 0.5)
        add(f"deck_edge_{side}", "左甲板边板" if sign < 0 else "右甲板边板", [length, 1.0, plate], [0, round(deck_y, 3), plate + height + plate / 2], "#9b7ede",
            "甲板边板合拢", "与舷侧板对接焊缝", "检查合拢间隙，左右对称施焊")
    return {"title": "双层底分段（模板骨架）", "parts": parts, "steps": steps}


def side_template(length=8.0, height=3.0, plate=0.2, frames=4):
    """舷侧分段骨架：外板竖直、肋骨横向均布、纵骨水平、甲板边板封顶。"""
    parts, steps = [], []
    def add(pid, name, size, pos, color, action, weld, note):
        parts.append({"id": pid, "name": name, "size": size, "position": pos, "color": color})
        steps.append({"part_id": pid, "action": action, "weld": weld, "note": note})
    add("shell", "舷侧外板", [length, plate, height], [0, 0, height / 2], "#4caf7d",
        "舷侧外板拼板定位", "拼板对接焊缝", "检查线型与平整度")
    for i in range(frames):
        x = -length / 2 + length * (i + 1) / (frames + 1)
        add(f"frame{i+1}", f"横向肋骨{i+1}", [plate, 0.8, height], [round(x, 3), 0.5, height / 2], "#e05b5b",
            f"横向肋骨{i+1}就位", "与外板角焊缝", "检查垂直度")
    add("stringer", "纵向骨材", [length - 0.4, plate, 0.6], [0, 0.2, height / 2], "#f2a541",
        "纵向骨材就位", "与外板、肋骨角焊缝", "分段退焊控变形")
    add("deck_edge", "甲板边板", [length, 1.0, plate], [0, 0.4, height + plate / 2], "#9b7ede",
        "甲板边板合拢", "与外板对接焊缝", "检查合拢间隙")
    return {"title": "舷侧分段（模板骨架）", "parts": parts, "steps": steps}


def make_plan(description, progress=print, max_rounds=3):
    """双层底走模板骨架（坐标公式生成）；其他分段模型填表+校验打回"""
    if "舷侧分段" in description:
        progress("🧩 识别为舷侧分段，使用模板骨架生成...")
        plan = side_template()
        progress(f"✅ 模板生成：{len(plan['parts'])} 个零件，{len(plan['steps'])} 步")
        return plan, 1
    if "双层底" in description or "底板" in description:
        progress("🧩 识别为双层底分段，使用模板骨架生成（坐标由公式计算）...")
        nums = {"两": 2, "二": 2, "三": 3, "四": 4, "五": 5}
        keel_m = re.search(r"([两二三四五\d])\s*[根道条]?\s*(?:纵向)?龙骨", description)
        rib_m = re.search(r"([两二三四五\d])\s*[根道条]?\s*(?:横向)?肋板", description)
        size_m = re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)", description)
        kw = {}
        if keel_m: kw["keels"] = nums.get(keel_m.group(1), int(keel_m.group(1)) if keel_m.group(1).isdigit() else 2)
        if rib_m: kw["ribs"] = nums.get(rib_m.group(1), int(rib_m.group(1)) if rib_m.group(1).isdigit() else 3)
        if size_m: kw["length"], kw["width"] = float(size_m.group(1)), float(size_m.group(2))
        kw["keels"] = min(kw.get("keels", 2), 3); kw["ribs"] = min(kw.get("ribs", 3), 4)
        progress(f"📐 模板参数：{kw}") 
        plan = double_bottom_template(**kw)
        errors = validate(plan)
        if errors:
            progress(f"❌ 模板校验异常：{'；'.join(errors)}")
        else:
            progress(f"✅ 模板生成并校验通过：{len(plan['parts'])} 个零件，{len(plan['steps'])} 步")
            return plan, 1
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": description},
    ]
    for round_no in range(1, max_rounds + 1):
        progress(f"📝 第 {round_no} 轮：模型填写零件参数表...")
        text = chat(messages)
        match = re.search(r"\{.*\}", text, re.S)
        try:
            plan = json.loads(match.group(0)) if match else None
        except json.JSONDecodeError:
            plan = None
        if plan is None:
            errors = ["输出不是合法 JSON"]
        else:
            errors = validate(plan)
        if not errors:
            progress(f"✅ 第 {round_no} 轮校验通过：{len(plan['parts'])} 个零件，{len(plan['steps'])} 步")
            return plan, round_no
        progress(f"❌ 第 {round_no} 轮校验不合格：{'；'.join(errors)}，打回重填")
        messages.append({"role": "assistant", "content": text})
        messages.append({"role": "user", "content": f"校验不合格：{'；'.join(errors)}。请修正后重新输出完整 JSON。"})
    raise RuntimeError("三轮校验仍未通过")


if __name__ == "__main__":
    plan, rounds = make_plan("一个船体底部双层底分段：底板、两根纵向龙骨、三道横向肋板、左右舷侧板")
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    print(f"共 {rounds} 轮通过校验")
