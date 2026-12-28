# 装配约束引擎
# 规则：图示尺寸为建模唯一依据；零件表尺寸仅参考；重量不作约束
# 约束类型：contact 贴合 / align 对齐 / gap 间隙 / weld 焊接连接 / contain 包含
TOL = 0.06  # m

def box(p):
    return [(p["position"][i] - p["size"][i] / 2, p["position"][i] + p["size"][i] / 2) for i in range(3)]

def check(parts, constraints):
    by_id = {p["id"]: p for p in parts}
    errors, warnings = [], []
    for c in constraints:
        a, b = by_id.get(c["a"]), by_id.get(c["b"])
        if not a or not b:
            errors.append(f"约束引用不存在构件: {c}"); continue
        ba, bb = box(a), box(b)
        gaps = [max(bb[i][0] - ba[i][1], ba[i][0] - bb[i][1]) for i in range(3)]
        t = c["type"]
        if t in ("contact", "weld"):
            if max(gaps) > TOL:
                errors.append(f"{a['name']} 与 {b['name']} 应贴合/焊接，实际间隙 {max(gaps):.2f}m")
        elif t == "gap":
            want = c.get("value", 0)
            if abs(max(gaps) - want) > TOL:
                errors.append(f"{a['name']} 与 {b['name']} 间隙应 {want}m，实际 {max(gaps):.2f}m")
        elif t == "align":
            axis = c.get("axis", 2)
            if abs(ba[axis][1] - bb[axis][1]) > TOL:
                errors.append(f"{a['name']} 与 {b['name']} 顶面对齐偏差 {abs(ba[axis][1]-bb[axis][1]):.2f}m")
        elif t == "contain":
            for i in (0, 1):
                if ba[i][0] < bb[i][0] - TOL or ba[i][1] > bb[i][1] + TOL:
                    errors.append(f"{a['name']} 超出 {b['name']} 范围（轴{i}）")
    return errors, warnings

def auto_constraints(parts):
    """按构件角色自动生成约束：框架贴合底板、全部包含于底板、框架顶面对齐"""
    cons = []
    bottom = next((p for p in parts if "底板" in p["name"]), None)
    frames = [p for p in parts if any(k in p["name"] for k in ("龙骨", "肋", "舷侧"))]
    if bottom:
        for f in frames:
            cons.append({"type": "weld", "a": f["id"], "b": bottom["id"], "seam": "角焊缝"})
            cons.append({"type": "contain", "a": f["id"], "b": bottom["id"]})
    for i in range(len(frames) - 1):
        cons.append({"type": "align", "a": frames[i]["id"], "b": frames[i + 1]["id"], "axis": 2})
    return cons
