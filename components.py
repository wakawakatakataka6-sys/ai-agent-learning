# 阶段2：根据小组图生成各构件的 3D 构件模型
# 构件 = 类型 + 尺寸 + 特征(开孔/缺口/坡口) + 材料重量，独立成件后再进阶段3约束组装
STEEL_DENSITY = 7850  # kg/m3

def classify(name):
    if "底板" in name or "边板" in name or "外板" in name: return "板件"
    if "龙骨" in name or "骨材" in name: return "纵向骨材"
    if "肋" in name: return "横向框架"
    if "舷侧" in name: return "板件"
    return "构件"

def features(name, size):
    f = []
    if "肋" in name: f.append("龙骨通过缺口")
    if "底板" in name: f.append("拼板坡口")
    if "舷侧" in name: f.append("合拢口余量")
    if min(size) <= 0.25: f.append(f"板厚{int(min(size)*1000)}mm")
    return f

def build_components(plan):
    comps = []
    for p in plan["parts"]:
        vol = p["size"][0] * p["size"][1] * p["size"][2]
        comps.append({
            "id": p["id"], "name": p["name"], "type": classify(p["name"]),
            "size": p["size"], "position": p["position"], "color": p["color"],
            "features": features(p["name"], p["size"]),
            "weight_kg": round(vol * STEEL_DENSITY, 1),
            "source": "小组图",
        })
    return comps

def summary(comps):
    total = round(sum(c["weight_kg"] for c in comps), 1)
    lines = [f"{c['name']}｜{c['type']}｜{'×'.join(str(s) for s in c['size'])}m｜{c['weight_kg']}kg｜{','.join(c['features'])}" for c in comps]
    lines.append(f"构件总数 {len(comps)}，总重 {total} kg")
    return "\n".join(lines)
