"""检查 Agent：提取后逐件审查约束，违规报警。确定性规则，不调模型。"""
import re

def check_component(parts_info, plan, contours, dims, outline, thickness_dirs, features):
    warnings, errors = [], []
    parts = (plan or {}).get("parts", [])
    # 1 销账
    have = {p.get("suffix") for p in parts}
    for p in parts_info:
        if p["suffix"] not in have:
            errors.append(f"{p['suffix']} 缺件未销账")
    if len(have) != len(parts):
        errors.append("件号重复")
    # 2 来源与变形
    for q in parts:
        if not q.get("source"):
            errors.append(f"{q.get('suffix')} 无几何来源")
        cm = q.get("contour_mm") or []
        if cm and q.get("outline_mm") and not q.get("arc_length_mm"):
            bw, bh = max(p[0] for p in cm), max(p[1] for p in cm)
            if abs(bw - q["outline_mm"][1]) > 30 or abs(bh - q["outline_mm"][0]) > 30:
                errors.append(f"{q.get('suffix')} 轮廓与外形不一致（疑似被拉长/变形）")
        if q.get("source") == "轴测推理待核对":
            warnings.append(f"{q.get('suffix')} 为推理件，待人工核对")
    # 3 与零件表参考规格比对（仅校验，偏差大报警不改尺寸）
    for p in parts_info:
        q = next((x for x in parts if x.get("suffix") == p["suffix"]), None)
        if not q:
            continue
        m = re.match(r"(FB)?([\d\.]+)\*([\d\.]+)\*([\d\.]+)", p["spec_ref"])
        if not m:
            continue
        a, b, c = float(m.group(2)), float(m.group(3)), float(m.group(4))
        if m.group(1) and not q.get("arc_length_mm"):  # 筋板：长度比对（弧带面板除外）
            length = max(q["size"][0], q["size"][2]) * 1000
            if c and abs(length - c) / c > 0.10:
                warnings.append(f"{p['suffix']} 筋板长 {round(length)} 与规格参考 {round(c)} 偏差>10%，待核对")
            dims_mm = sorted(round(v * 1000) for v in q["size"])
            if a and not any(abs(d - a) / a <= 0.10 for d in dims_mm):
                warnings.append(f"{p['suffix']} 宽度 {dims_mm} 与规格参考宽 {round(a)} 不符，待核对")
            if b and not any(abs(d - b) / b <= 0.10 for d in dims_mm):
                warnings.append(f"{p['suffix']} 厚度 {dims_mm} 与规格参考厚 {round(b)} 不符，待核对")
        elif not m.group(1) and b and c and q.get("outline_mm"):
            ref = sorted([b, c]); got = sorted(q["outline_mm"])
            if abs(got[0]-ref[0])/ref[0] > 0.08 or abs(got[1]-ref[1])/ref[1] > 0.08:
                warnings.append(f"{p['suffix']} 外形 {got} 与表参考 {ref} 偏差>8%，以图示为准待核对")
    # 4 开孔：有 D 标注必须有孔
    if any("开孔" in f["type"] for f in features):
        if not any(q.get("holes_mm") for q in parts):
            errors.append("图示有开孔标注但未生成孔")
    # 5 板厚符号
    td = {t["suffix"] for t in thickness_dirs}
    for p in parts_info:
        if not p["suffix"].startswith("S") and p["suffix"] not in td:
            warnings.append(f"{p['suffix']} 未识别到板厚符号")
    # 6 板轮廓重叠
    plates = [c for c in contours if c["kind"] == "plate"]
    for i in range(len(plates)):
        for j in range(i+1, len(plates)):
            a, b = plates[i]["rect"], plates[j]["rect"]
            ox = max(0, min(a[2], b[2]) - max(a[0], b[0]))
            oy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
            area = min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1]))
            if area and ox*oy/area > 0.5:
                errors.append(f"{plates[i].get('suffix')}/{plates[j].get('suffix')} 板轮廓大面积重叠")

    # 7 重量比对：模型重量(几何x7850) vs 零件表重量，仅校验报警不改尺寸
    def _area(pts):
        return abs(sum(pts[i][0]*pts[(i+1)%len(pts)][1]-pts[(i+1)%len(pts)][0]*pts[i][1] for i in range(len(pts))))/2 if len(pts)>2 else 0
    weight_compare=[]
    for p in parts_info:
        q=next((x for x in parts if x.get("suffix")==p["suffix"]),None)
        ref=p.get("weight_kg") or 0
        if not q or not ref: continue
        if q.get("arc_length_mm"):
            model=q["arc_length_mm"]*200*q["size"][1]*1000*7850/1e9
        elif q.get("contour_mm"):
            area=_area(q["contour_mm"])-sum(_area(h) for h in q.get("holes_mm") or [])
            thick=q["size"][1]*1000
            model=area*thick*7850/1e9
        elif q.get("profile")=="trapezoid":
            sx,sy,sz=[v*1000 for v in q["size"]]
            model=sx*sy*sz*(1+q.get("top_ratio",1))/2*7850/1e9
        else:
            sx,sy,sz=[v*1000 for v in q["size"]]
            model=sx*sy*sz*7850/1e9
        dev=(model-ref)/ref*100
        weight_compare.append({"suffix":p["suffix"],"model_kg":round(model,1),"ref_kg":ref,"dev_pct":round(dev,1)})
        if abs(dev)>15:
            warnings.append(f"{p['suffix']} 模型重 {model:.0f}kg 与零件表重 {ref:.0f}kg 偏差 {dev:+.0f}%，待核对")

    # 8 连通性：每件必须与另一件贴合/相交，悬空=不合格
    if len(parts)>1:
        def _box(q): return [(q["position"][i]-q["size"][i]/2,q["position"][i]+q["size"][i]/2) for i in range(3)]
        for a in parts:
            ba=_box(a)
            if not any(b is not a and all(ba[i][0]-0.3<=_box(b)[i][1] and _box(b)[i][0]-0.3<=ba[i][1] for i in range(3)) for b in parts):
                errors.append(f"{a.get('suffix')} 与其他零件不连通（悬空）")
    verdict = "不合格" if errors else ("警告待核对" if warnings else "通过")
    return {"verdict": verdict, "errors": errors, "warnings": warnings, "weight_compare": weight_compare}
