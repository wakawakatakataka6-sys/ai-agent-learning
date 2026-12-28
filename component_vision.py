# 组件图示尺寸提取：矢量解析优先（CAD PDF 的尺寸标注是带坐标文本）
# 规则：图示尺寸为建模唯一依据；零件表尺寸仅参考；重量、焊缝长度不作建模依据（不准确）
# 流程（Waka 定）：先读零件表定件数 -> 平面图轮廓分类（板/面板弧带/开孔）-> 对件，缺件补生成并标注来源
import re

import fitz  # PyMuPDF

def _face_contour(page, seed):
    """线段拼合：以标注位置为种子，沿线段图找封闭面（缺板边界线未连成闭合路径时用）"""
    import math
    from collections import defaultdict
    segs = []
    for d in page.get_drawings():
        r = d["rect"]
        if r.y0 < page.rect.height * 0.35 or r.x0 > page.rect.width * 0.75:
            continue
        for it in d["items"]:
            if it[0] == "l":
                segs.append(((it[1].x, it[1].y), (it[2].x, it[2].y)))
            elif it[0] in ("re", "qu"):
                rc = it[1]
                if it[0] == "re":
                    pts = [(rc.x0, rc.y0), (rc.x1, rc.y0), (rc.x1, rc.y1), (rc.x0, rc.y1)]
                else:
                    pts = [(rc.ul.x, rc.ul.y), (rc.ur.x, rc.ur.y), (rc.lr.x, rc.lr.y), (rc.ll.x, rc.ll.y)]
                for i in range(4):
                    segs.append((pts[i], pts[(i + 1) % 4]))
            elif it[0] == "c":
                prev = None
                for k in range(9):
                    t = k / 8
                    x = (1-t)**3*it[1].x + 3*(1-t)**2*t*it[2].x + 3*(1-t)*t*t*it[3].x + t**3*it[4].x
                    y = (1-t)**3*it[1].y + 3*(1-t)**2*t*it[2].y + 3*(1-t)*t*t*it[3].y + t**3*it[4].y
                    if prev:
                        segs.append((prev, (x, y)))
                    prev = (x, y)
    snap = lambda p: (round(p[0]), round(p[1]))
    pts_all = set()
    for a, b in segs:
        pts_all.add(snap(a)); pts_all.add(snap(b))
    edges = set()
    for a, b in segs:
        a, b = snap(a), snap(b)
        if a == b:
            continue
        on = [a, b]
        vx, vy = b[0]-a[0], b[1]-a[1]
        L = math.hypot(vx, vy)
        for p in pts_all:
            if p in (a, b):
                continue
            t = ((p[0]-a[0])*vx + (p[1]-a[1])*vy) / (L*L)
            if 0.01 < t < 0.99 and abs((p[0]-a[0])*vy - (p[1]-a[1])*vx) / L < 1.5:
                on.append(p)
        on = sorted(set(on), key=lambda p: math.dist(a, p))
        for i in range(len(on) - 1):
            if on[i] != on[i+1]:
                edges.add(tuple(sorted((on[i], on[i+1]))))
    adj = defaultdict(list)
    for a, b in edges:
        adj[a].append(b); adj[b].append(a)
    for n in adj:
        adj[n] = sorted(set(adj[n]), key=lambda q: math.atan2(q[1]-n[1], q[0]-n[0]))
    visited, faces = set(), []
    for a, b in edges:
        for start in ((a, b), (b, a)):
            if start in visited:
                continue
            path, cur = [], start
            for _ in range(2000):
                if cur in visited:
                    break
                visited.add(cur); path.append(cur[0])
                u, v = cur
                nbrs = adj[v]
                cur = (v, nbrs[(nbrs.index(u) - 1) % len(nbrs)])
                if cur == start:
                    break
            if len(path) >= 3:
                area = sum(path[i][0]*path[(i+1) % len(path)][1] - path[(i+1) % len(path)][0]*path[i][1]
                           for i in range(len(path))) / 2
                faces.append((area, path))
    def pip(pt, poly):
        x, y = pt; inside = False
        for i in range(len(poly)):
            x1, y1 = poly[i]; x2, y2 = poly[(i+1) % len(poly)]
            if (y1 > y) != (y2 > y) and x < (x2-x1)*(y-y1)/(y2-y1) + x1:
                inside = not inside
        return inside
    cand = [(a, p) for a, p in faces if a > 0 and pip(seed, p)]
    if not cand:
        return None
    cand.sort(key=lambda t: t[0])
    area, path = cand[0]
    xs = [p[0] for p in path]; ys = [p[1] for p in path]
    rect = [min(xs), min(ys), max(xs), max(ys)]
    return {"rect": rect, "pts": [[float(x), float(y)] for x, y in path], "kind": "plate"}


def extract_component(pdf_bytes: bytes, page_no: int):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[page_no - 1]
    words = page.get_text("words")
    dims = []
    for x0, y0, x1, y1, text, *_ in words:
        if re.fullmatch(r"\d{2,5}", text):
            v = int(text)
            if 10 <= v <= 9999 and x0 < page.rect.width * 0.78:  # 排除右侧表格区（焊缝长度/重量等不作依据）
                dims.append({"value_mm": v, "x": round(x0), "y": round(y0)})
    # 零件表：先定组件由几个零件组成（件号/规格/数量；规格仅参考，不作建模依据）
    text_all = page.get_text()
    parts_info = []
    for pid, spec, qty, wt in re.findall(r"(BAM322P-[A-Z0-9\-]+)\s+((?:FB)?[\d\.]+\*[\d\.]+\*[\d\.]+)\s+(\d+)\s*EH36\D{0,3}([\d\.]+)", text_all):
        if pid not in [p["id"] for p in parts_info]:
            parts_info.append({"id": pid, "suffix": pid.rsplit("-", 1)[-1], "spec_ref": spec,
                               "qty": int(qty), "weight_kg": float(wt)})
    # 同组件编号在全册的关联页（图示信息可互为依据）
    related_pages = []
    if parts_info:
        comp = parts_info[0]["id"].rsplit("-", 1)[0]
        for i in range(len(doc)):
            if comp in doc[i].get_text():
                related_pages.append(i + 1)
    # 加工特征识别：节点详图文本关键词
    features = []
    if re.search(r"CHAMFERING|削斜", text_all):
        m = re.search(r"1\s*[:：]\s*3", text_all)
        features.append({"type": "面板两端削斜", "ratio": "1:3" if m else None})
    if "PARTIAL PENETRATION" in text_all or "深熔" in text_all:
        features.append({"type": "深熔焊倒角"})
    if "GRINDING" in text_all or "打磨" in text_all:
        features.append({"type": "边缘打磨"})
    hole_labels = re.findall(r"\bD(\d{2,5})\b", text_all)
    if hole_labels:
        features.append({"type": "开孔", "ratio": "D" + hole_labels[0]})
    # 板厚符号识别：件号标注旁的线（末端带波浪记号），线方向=板厚装配方向（Waka 定）
    import math as _m
    thickness_dirs = []
    _segs = []
    for _dr in page.get_drawings():
        if len(_dr["items"]) == 1 and _dr["items"][0][0] == "l":
            _p, _q = _dr["items"][0][1], _dr["items"][0][2]
            if 25 < _m.dist((_p.x, _p.y), (_q.x, _q.y)) < 60:
                _segs.append((_p, _q))
    _seen = set()
    for _b in page.get_text("dict")["blocks"]:
        for _l in _b.get("lines", []):
            _txt = "".join(_s["text"] for _s in _l["spans"])
            _mm = re.fullmatch(r"-([A-Z]\d)", _txt)
            if not _mm or _l["bbox"][0] > page.rect.width * 0.7 or _mm.group(1) in _seen:
                continue
            _cx, _cy = (_l["bbox"][0] + _l["bbox"][2]) / 2, (_l["bbox"][1] + _l["bbox"][3]) / 2
            _best = None
            for _p, _q in _segs:
                _dist = _m.dist((_cx, _cy), ((_p.x + _q.x) / 2, (_p.y + _q.y) / 2))
                if _dist < 25 and (_best is None or _dist < _best[0]):
                    _best = (_dist, _p, _q)
            if _best:
                _seen.add(_mm.group(1))
                _, _p, _q = _best
                _ang = round(_m.degrees(_m.atan2(_q.y - _p.y, _q.x - _p.x)))
                _compass = {-90: "图面向上", 90: "图面向下", 0: "图面向右", 180: "图面向左", -180: "图面向左"}.get(_ang, f"图面{_ang}°方向")
                thickness_dirs.append({"suffix": _mm.group(1), "angle_deg": _ang, "direction": _compass,
                                       "line": [round(_p.x, 1), round(_p.y, 1), round(_q.x, 1), round(_q.y, 1)]})
    # 板厚标注如 40.0EH36
    thick = [float(m) for m in re.findall(r"([\d\.]+)EH36", page.get_text())]
    # 外形与轮廓联合匹配：大路径包围盒比例应与外形标注对比例一致
    big_dims = sorted({d["value_mm"] for d in dims if d["value_mm"] >= 500}, reverse=True)
    outline = big_dims[:2]
    cands = [d for d in page.get_drawings() if d["rect"].width > 80 and d["rect"].height > 80 and len(d["items"]) >= 4]
    best_score = None
    for d in cands:
        r = d["rect"]
        ratio = min(r.width, r.height) / max(r.width, r.height)
        for a in big_dims:
            for b in big_dims:
                if b < a and abs(b / a - ratio) < 0.01:
                    score = r.width * r.height
                    if best_score is None or score > best_score:
                        best_score, outline = score, [a, b]
    plan = None
    contour = []
    contour_rect = None
    if len(outline) >= 2:
        target = outline[1] / outline[0]
        cands = [d for d in page.get_drawings() if d["rect"].width > 80 and d["rect"].height > 80 and len(d["items"]) >= 4]
        if cands:
            best = max(cands, key=lambda d: d["rect"].width * d["rect"].height if abs(min(d["rect"].width, d["rect"].height) / max(d["rect"].width, d["rect"].height) - target) < 0.01 else 0)
            r = best["rect"]
            contour_rect = [r.x0, r.y0, r.x1, r.y1]
            sx, sy = outline[1] / r.width, outline[0] / r.height
            for it in best["items"]:
                for p in it[1:]:
                    pt = [round((p.x - r.x0) * sx), round((p.y - r.y0) * sy)]
                    if not contour or contour[-1] != pt:
                        contour.append(pt)
    # 多轮廓分类：闭合=板件；开放弧线=面板内边线（拼弧带）；板内近圆闭合=开孔
    import math as _math
    contours = []
    for d in page.get_drawings():
        r = d["rect"]
        if r.width > 60 and r.height > 60 and len(d["items"]) >= 4 and r.y0 > page.rect.height * 0.35:
            pts = []
            for it in d["items"]:
                for p in it[1:]:
                    pt = [round(p.x, 1), round(p.y, 1)]
                    if not pts or pts[-1] != pt:
                        pts.append(pt)
            gap = _math.dist(pts[0], pts[-1]) if len(pts) > 1 else 0
            contours.append({"rect": [r.x0, r.y0, r.x1, r.y1], "pts": pts,
                             "kind": "plate" if gap < 2 else "open"})
    contours = sorted(contours, key=lambda c: -(c["rect"][2]-c["rect"][0])*(c["rect"][3]-c["rect"][1]))[:4]
    # 开孔：完全落在另一块板内、近圆形、面积小于外板一半
    for c in contours:
        if c["kind"] != "plate":
            continue
        w, h = c["rect"][2]-c["rect"][0], c["rect"][3]-c["rect"][1]
        if not (0.75 <= w / h <= 1.33):
            continue
        for o in contours:
            if o is c or o["kind"] != "plate":
                continue
            ow, oh = o["rect"][2]-o["rect"][0], o["rect"][3]-o["rect"][1]
            if (o["rect"][0] < c["rect"][0] and o["rect"][1] < c["rect"][1]
                    and o["rect"][2] > c["rect"][2] and o["rect"][3] > c["rect"][3]
                    and w * h < 0.5 * ow * oh):
                c["kind"] = "hole"
                break
    # 小开孔（腰圆孔 800x600 等）：板内小闭合轮廓，之前被尺寸门槛漏掉
    _plate_rects = [c["rect"] for c in contours if c["kind"] == "plate"]
    for d in page.get_drawings():
        r = d["rect"]
        if not (20 < r.width < 70 and 20 < r.height < 70 and len(d["items"]) >= 8
                and r.y0 > page.rect.height * 0.35):
            continue
        _cx, _cy = (r.x0+r.x1)/2, (r.y0+r.y1)/2
        if not any(pr[0] < _cx < pr[2] and pr[1] < _cy < pr[3]
                   and r.width * r.height < 0.25 * (pr[2]-pr[0]) * (pr[3]-pr[1]) for pr in _plate_rects):
            continue
        pts = []
        for it in d["items"]:
            for p in it[1:]:
                if hasattr(p, "x"):
                    pt = [round(p.x, 1), round(p.y, 1)]
                    if not pts or pts[-1] != pt:
                        pts.append(pt)
        if len(pts) > 2 and _math.dist(pts[0], pts[-1]) < 2:
            if not any(abs(c["rect"][0]-r.x0) < 2 and abs(c["rect"][1]-r.y0) < 2 for c in contours):
                contours.append({"rect": [r.x0, r.y0, r.x1, r.y1], "pts": pts, "kind": "hole"})
    for c in contours:
        if c["kind"] != "open":
            continue
        plates = [o for o in contours if o["kind"] == "plate"]
        if not plates:
            continue
        outer = max(plates, key=lambda o: (o["rect"][2]-o["rect"][0])*(o["rect"][3]-o["rect"][1]))
        op = outer["pts"]
        def _nearest(pt):
            return min(range(len(op)), key=lambda i: _math.dist(op[i], pt))
        i, j = sorted((_nearest(c["pts"][0]), _nearest(c["pts"][-1])))
        chain_a, chain_b = op[i:j+1], op[j:] + op[:i+1]
        def _mean_dist(chain):
            return sum(min(_math.dist(p, q) for q in c["pts"]) for p in chain) / len(chain)
        chain = chain_a if _mean_dist(chain_a) < _mean_dist(chain_b) else chain_b
        if _math.dist(chain[0], c["pts"][0]) > _math.dist(chain[-1], c["pts"][0]):
            chain = chain[::-1]
        band = chain + c["pts"][::-1]  # 腹板弧边 + 面板内弧线 = 面板弧带，两端收窄即削斜
        xs = [p[0] for p in band]; ys = [p[1] for p in band]
        c["pts"], c["rect"], c["kind"] = band, [min(xs), min(ys), max(xs), max(ys)], "face"
    import base64 as _b64
    pix = page.get_pixmap(dpi=110)
    page_img = "data:image/jpeg;base64," + _b64.b64encode(pix.tobytes("jpeg")).decode()
    missing_parts = []
    if contours and len(outline) >= 2:
        # 按轮廓生成零件：比例尺由图示外形校准（最大轮廓对应外形）；开孔挂到所在板上
        solid = [c for c in contours if c["kind"] in ("plate", "face")]
        holes = [c for c in contours if c["kind"] == "hole"]
        main = [min(c["rect"][0] for c in solid), min(c["rect"][1] for c in solid),
                max(c["rect"][2] for c in solid), max(c["rect"][3] for c in solid)]
        # 比例尺校准：每块板轮廓比例与标注尺寸对匹配，取一致的 mm/pt（防选错外形对）
        _scales = []
        for c in solid:
            if c["kind"] != "plate":
                continue
            _w, _h = c["rect"][2]-c["rect"][0], c["rect"][3]-c["rect"][1]
            for a in big_dims:
                for b in big_dims:
                    if abs(b/a - min(_w,_h)/max(_w,_h)) < 0.01:
                        _scales.append(a/max(_w,_h))
        if _scales:
            _scales.sort()
            scale = max(_scales) / 1000
            outline = [round(max(main[3]-main[1], main[2]-main[0]) * scale * 1000),
                       round(min(main[3]-main[1], main[2]-main[0]) * scale * 1000)]
        else:
            scale = outline[0] / max(main[3] - main[1], main[2] - main[0]) / 1000
        parts, steps = [], []
        colors = ["#5b8def", "#f2a541", "#7bc47f", "#c792ea"]
        # 件号分配：S 开头=面板/筋板，A/K 开头=板件，按零件表顺序对件
        plate_suffixes = [p["suffix"] for p in parts_info if not p["suffix"].startswith("S")]
        face_suffixes = [p["suffix"] for p in parts_info if p["suffix"].startswith("S")]
        used = set()
        for i, c in enumerate(solid):
            r = c["rect"]
            w_m, h_m = (r[2] - r[0]) * scale, (r[3] - r[1]) * scale
            pts_mm = [[round((p[0] - r[0]) * scale * 1000), round((p[1] - r[1]) * scale * 1000)] for p in c["pts"]]
            has_face = any(x.get("kind") == "face" for x in solid)
            chamfer = next((f for f in features if "削斜" in f["type"]), None)
            _sym = next((t["suffix"] for t in thickness_dirs
                         if r[0]-5 <= t["line"][0] <= r[2]+5 and r[1]-5 <= (t["line"][1]+t["line"][3])/2 <= r[3]+5), None)
            if c.get("kind") == "face":
                name, action, weld = "面板", "面板装配焊接（沿弧边）", "角焊缝"
                note = "弧形面板两端削斜" + (f" {chamfer['ratio']}" if chamfer and chamfer.get("ratio") else "") + "，贴腹板弧边装配"
                suffix = _sym or (face_suffixes.pop(0) if face_suffixes else None)
            elif has_face and i == 0:
                name, action, weld = "腹板", "腹板定位", "—"
                note = f"图示外形 {outline}mm，板厚 {thick[0] if thick else '?'}mm"
                suffix = _sym or (plate_suffixes.pop(0) if plate_suffixes else None)
            else:
                name, action, weld = f"板件{i+1}", f"板件{i+1}定位装配", "对接/角焊缝（按节点）"
                note = f"图示外形 {outline}mm，板厚 {thick[0] if thick else '?'}mm"
                suffix = _sym or (plate_suffixes.pop(0) if plate_suffixes else None)
            if suffix:
                if suffix in plate_suffixes: plate_suffixes.remove(suffix)
                if suffix in face_suffixes: face_suffixes.remove(suffix)
                used.add(suffix)
            c["suffix"] = suffix
            if c.get("kind") == "face":
                # 面板弧带：长度是弧长（轮廓周长/2），不是包围盒跨度；宽 200 为节点详图注
                import math as _m
                _per = sum(_m.hypot(pts_mm[j+1][0]-pts_mm[j][0], pts_mm[j+1][1]-pts_mm[j][1]) for j in range(len(pts_mm)-1))
                _arc = _per / 2
                part = {"id": f"plate{i+1}", "name": name, "suffix": suffix, "source": "面板弧带",
                        "size": [h_m, (thick[0] / 1000 if thick else 0.04), w_m],
                        "position": [((r[1]+r[3])/2-(main[1]+main[3])/2)*scale, 0, ((main[0]+main[2])/2-(r[0]+r[2])/2)*scale], "color": colors[i % 4],
                        "contour_mm": pts_mm, "outline_mm": [round(_arc), 200], "arc_length_mm": round(_arc)}
            else:
                part = {"id": f"plate{i+1}", "name": name, "suffix": suffix, "source": "闭合轮廓",
                        "size": [h_m, (thick[0] / 1000 if thick else 0.03), w_m],
                        "position": [((r[1]+r[3])/2-(main[1]+main[3])/2)*scale, 0, ((main[0]+main[2])/2-(r[0]+r[2])/2)*scale], "color": colors[i % 4],
                        "contour_mm": pts_mm, "outline_mm": [round(h_m * 1000), round(w_m * 1000)]}
            part_holes = []
            for hc in holes:
                hr = hc["rect"]
                if r[0] <= (hr[0]+hr[2])/2 <= r[2] and r[1] <= (hr[1]+hr[3])/2 <= r[3]:
                    part_holes.append([[round((p[0] - r[0]) * scale * 1000),
                                         round((p[1] - r[1]) * scale * 1000)] for p in hc["pts"]])
            _td = next((t for t in thickness_dirs if t["suffix"] == suffix), None)
            if _td:
                part["thickness_dir"] = _td["direction"]
                note += f"；板厚方向 {_td['direction']}（板厚符号）"
            if part_holes:
                part["holes_mm"] = part_holes
                note += f"；开孔 {len(part_holes)} 处" + (f" D{hole_labels[0]}" if hole_labels else "")
            parts.append(part)
            steps.append({"part_id": f"plate{i+1}", "action": action, "weld": weld, "note": note})
        # 对件：零件表有、轮廓没生成的件（多为筋板/扁钢，主视图只见一条线）补生成
        for p in parts_info:
            if p["suffix"] in used:
                continue
            missing_parts.append(p["suffix"])
            m = re.match(r"FB([\d\.]+)\*([\d\.]+)\*([\d\.]+)", p["spec_ref"])
            if not m:
                # 缺板：以板厚符号位置为种子线段拼合找面
                _td = next((t for t in thickness_dirs if t["suffix"] == p["suffix"]), None)
                _seed = ((_td["line"][0] - 12, (_td["line"][1] + _td["line"][3]) / 2) if _td else None)
                _fc = _face_contour(page, _seed) if _seed else None
                if _fc:
                    _r = _fc["rect"]
                    _area = abs(sum(_fc["pts"][i][0]*_fc["pts"][(i+1) % len(_fc["pts"])][1]
                                    - _fc["pts"][(i+1) % len(_fc["pts"])][0]*_fc["pts"][i][1]
                                    for i in range(len(_fc["pts"]))) / 2)
                    # 拼合面按图示轮廓原样生成，不拉长不对齐（Waka 2026-12-27 指正）
                    _fc["suffix"] = p["suffix"]
                    contours.append(_fc)
                    r = _fc["rect"]
                    w_m, h_m = (r[2]-r[0]) * scale, (r[3]-r[1]) * scale
                    pid = f"plate{len(parts)+1}"
                    parts.append({"id": pid, "name": "板件", "suffix": p["suffix"], "source": "线段拼合",
                                  "size": [h_m, (thick[0]/1000 if thick else 0.03), w_m],
                                  "position": [((r[1]+r[3])/2-(main[1]+main[3])/2)*scale, 0, ((main[0]+main[2])/2-(r[0]+r[2])/2)*scale], "color": "#7bc47f",
                                  "contour_mm": [[round((q[0]-r[0])*scale*1000), round((q[1]-r[1])*scale*1000)] for q in _fc["pts"]],
                                  "outline_mm": [round(h_m*1000), round(w_m*1000)],
                                  "thickness_dir": _td["direction"] if _td else None})
                    steps.append({"part_id": pid, "action": f"板件 {p['suffix']} 定位装配", "weld": "对接焊缝（按节点）",
                                  "note": f"对件补生成：边界线段拼合，板厚方向 {_td['direction'] if _td else '未识别'}"})
                    continue
            fb_w, fb_t = (float(m.group(1)), float(m.group(2))) if m else (200.0, 15.0)
            # 在主视图板内找筋板侧视线（长横线）定位置与长度，位置来自图示，高度取扁钢规格待确认
            line, vertical = None, False
            # 先按件号标签定位：标签旁、长度与规格长相符的细线才是该筋板（防误抓中心线/尺寸线）
            _lab = None
            for _b in page.get_text("dict")["blocks"]:
                for _l in _b.get("lines", []):
                    for _sp in _l["spans"]:
                        if _sp["text"].strip() in (f"-{p['suffix']}", p["suffix"]):
                            _lab = _sp["bbox"]
            if _lab and m and scale:
                _exp = float(m.group(3)) / 1000 / scale
                _best = None
                for d in page.get_drawings():
                    r = d["rect"]
                    _bb = [min(c["rect"][0] for c in solid), min(c["rect"][1] for c in solid),
                           max(c["rect"][2] for c in solid), max(c["rect"][3] for c in solid)] if solid else main
                    if not (_bb[0]-6 <= r.x0 and r.x1 <= _bb[2]+6 and _bb[1]-6 <= r.y0 and r.y1 <= _bb[3]+6):
                        continue
                    _len = max(r.width, r.height)
                    if min(r.width, r.height) > 4 or _len < 20:
                        continue
                    if _len > 0.95 * max(main[2]-main[0], main[3]-main[1]):
                        continue
                    _cx, _cy = (r.x0+r.x1)/2, (r.y0+r.y1)/2
                    _dist = ((_cx-(_lab[0]+_lab[2])/2)**2 + (_cy-(_lab[1]+_lab[3])/2)**2) ** 0.5
                    _score = abs(_len-_exp) + _dist * 0.5
                    if _best is None or _score < _best[0]:
                        _best = (_score, r, r.height > r.width)
                if _best and _best[0] < _exp * 0.6:
                    line, vertical = _best[1], _best[2]
            for d in page.get_drawings() if line is None else []:
                r = d["rect"]
                inside = (main[0] <= r.x0 and r.x1 <= main[2] and main[1] < r.y0 and r.y1 < main[3])
                if not inside:
                    continue
                if r.height < 3 and r.width > 0.4 * (main[2] - main[0]):
                    if line is None or r.width > max(line.width, line.height):
                        line, vertical = r, False
                elif r.width < 3 and r.height > 0.25 * (main[3] - main[1]):
                    if line is None or r.height > max(line.width, line.height):
                        line, vertical = r, True
            # 结构线虚实定装配侧：实线=上方装配，虚线=下方装配（Waka 定）；虚线在 PDF 里是一串短线段
            _rows = {}
            for _d in page.get_drawings():
                if len(_d["items"]) != 1 or _d["items"][0][0] != "l":
                    continue
                _p, _q = _d["items"][0][1], _d["items"][0][2]
                if _p.y < page.rect.height * 0.35:
                    continue
                if abs(_p.y - _q.y) < 0.6 and 4 < abs(_p.x - _q.x) < 25:
                    _rows.setdefault(("h", round(_p.y)), []).append((min(_p.x, _q.x), max(_p.x, _q.x)))
                if abs(_p.x - _q.x) < 0.6 and 4 < abs(_p.y - _q.y) < 25:
                    _rows.setdefault(("v", round(_p.x)), []).append((min(_p.y, _q.y), max(_p.y, _q.y)))
            # 只看该零件显示位置那条结构线本身的虚实，别处虚线（中心线等）不算
            _dashed = False
            if line is not None:
                for (_dir, _coord), _v in _rows.items():
                    if len(_v) < 3 or max(b for a, b in _v) - min(a for a, b in _v) <= 60:
                        continue
                    if _dir == "h" and not vertical and abs(_coord - (line.y0 + line.y1) / 2) < 1.5:
                        _dashed = True
                    if _dir == "v" and vertical and abs(_coord - (line.x0 + line.x1) / 2) < 1.5:
                        _dashed = True
            else:
                # 筋板线本身是虚线串时，用虚线串位置作筋板线
                import fitz as _fitz
                for (_dir, _coord), _v in _rows.items():
                    _span = max(b for a, b in _v) - min(a for a, b in _v) if _v else 0
                    if len(_v) >= 3 and _span > 60:
                        _a, _b = min(a for a, b in _v), max(b for a, b in _v)
                        if _dir == "h" and main[1] < _coord < main[3]:
                            line, vertical, _dashed = _fitz.Rect(_a, _coord, _b, _coord), False, True
                            break
                        if _dir == "v" and main[0] < _coord < main[2]:
                            line, vertical, _dashed = _fitz.Rect(_coord, _a, _coord, _b), True, True
                            break
            _side = "下方" if _dashed else "上方"
            if line is not None and solid and m:
                r0 = solid[0]["rect"]
                length_m = max(line.width, line.height) * scale
                x = ((line.y0 + line.y1) / 2 - (main[1]+main[3])/2) * scale
                z = ((main[0]+main[2])/2 - (line.x0 + line.x1) / 2) * scale
                pid = f"stiff{len(parts)+1}"
                size = [length_m, fb_w / 1000, fb_t / 1000] if vertical else [fb_t / 1000, fb_w / 1000, length_m]
                # 重量推理两边斜型（仅限 2D 图显示不出轮廓的零件，如筋板只见一条线）：实际重量/矩形重量 = 梯形面积比，顶边比 = 2*面积比-1；能从图里读轮廓的零件不用推理
                _rect_w = fb_w/1000 * fb_t/1000 * (float(m.group(3))/1000) * 7850
                _ratio = (p.get("weight_kg") or _rect_w) / _rect_w if _rect_w else 1
                _top = max(0.0, min(1.0, 2 * _ratio - 1))
                parts.append({"id": pid, "name": "两边斜型筋板", "suffix": p["suffix"], "source": "筋板侧视线+重量推理斜型",
                              "profile": "trapezoid", "top_ratio": round(_top, 3),
                              "size": size,
                              "position": [x, (fb_w / 2000) * (1 if _side == "上方" else -1), z],
                              "assembly_side": _side, "color": "#f2a541"})
                contours.append({"rect": [line.x0, line.y0, line.x1, line.y1],
                                 "pts": [[line.x0, line.y0], [line.x1, line.y1]],
                                 "kind": "stiffener", "suffix": p["suffix"]})
                steps.append({"part_id": pid, "action": f"筋板 {p['suffix']} 装配焊接", "weld": "角焊缝",
                              "note": f"结构线{'虚线' if _dashed else '实线'}，从{_side}装配；两边斜型筋板：长{round(length_m*1000)}宽{round(fb_w)}，重量推理顶边{round(length_m*_top*1000)}mm、两边各斜削{round(length_m*(1-_top)/2*1000)}mm"})
        # 仍缺件：平面图显示不出的件，参考轴测示意按平面图尺寸推理补件（标待核对）
        _have = {q.get("suffix") for q in parts}
        for p in parts_info:
            if p["suffix"] not in _have:
                _pid = f"infer{len(parts)+1}"
                parts.append({"id": _pid, "name": "推理件", "suffix": p["suffix"], "source": "轴测推理待核对",
                              "size": [outline[0]/1000 if len(outline) > 0 else 1, 0.03,
                                       outline[1]/1000 if len(outline) > 1 else 1],
                              "position": [0, -0.15, 0.2], "color": "#b39ddb"})
                steps.append({"part_id": _pid, "action": f"推理件 {p['suffix']} 装配", "weld": "按节点",
                              "note": "平面图未显示，参考轴测示意按平面图尺寸推理，待人工核对"})
        plan = {"title": f"组件模型 第{page_no}页", "parts": parts, "steps": steps}
    # 阶段4/5：装配顺序演练 + 每工序工艺要求（技术/安全/质量/精度）
    process_reqs = []
    if plan:
        for i, st in enumerate(plan["steps"]):
            part = next((q for q in plan["parts"] if q["id"] == st["part_id"]), {})
            t = thick[0] if thick else None
            req = {"step": i + 1, "action": st["action"], "weld": st["weld"],
                   "技术": st["note"],
                   "安全": "吊装就位后点固，焊接区域防火防烫，高空作业系安全带",
                   "质量": "焊缝外观检查，无裂纹、未熔合、咬边超标；" + ("深熔焊坡口角度与钝边按节点详图" if any("深熔" in f["type"] for f in features) else "角焊缝焊脚尺寸按图纸"),
                   "精度": f"定位偏差 ≤3mm，板厚 {t}mm" if t else "定位偏差 ≤3mm"}
            if any("削斜" in f["type"] for f in features) and part.get("source") == "面板弧带":
                req["技术"] += "；面板两端削斜 1:3，缓焊区留置"
            process_reqs.append(req)
    # 销账清单：零件表每件必须有几何来源，销不掉明确报警，绝不静默漏件
    checklist = []
    for p in parts_info:
        gen = next((q for q in (plan or {}).get("parts", []) if q.get("suffix") == p["suffix"]), None)
        checklist.append({"suffix": p["suffix"], "spec_ref": p["spec_ref"],
                          "status": "已生成" if gen else "缺件",
                          "source": gen.get("source") if gen else None})
    # 检查 Agent：提取后逐件审查（checker.py），违规报警不静默修正
    from checker import check_component
    _chk = check_component(parts_info, plan, contours, dims, outline, thickness_dirs, features)
    warnings = _chk["errors"] + _chk["warnings"]
    is_scan = len(page.get_drawings()) < 10 and not dims
    return {
        "page": page_no,
        "method": "scan_needs_ocr" if is_scan else "vector",
        "confidence": "低（扫描型，需人工核对）" if is_scan else "高（矢量标注原文）",
        "outline_mm": outline, "assembly_orientation": ("Upside down" if "Upside" in page.get_text() else "Upright" if "Upright" in page.get_text() else None),
        "cog_mm": (lambda m: [int(m.group(1)), int(m.group(2)), int(m.group(3))] if m else None)(re.search(r"\b(\d{6})\s+(\d{5})\s+(\d{5})\b", page.get_text())),
        "thickness_mm": thick[0] if thick else None,
        "dims": sorted(dims, key=lambda d: -d["value_mm"]),
        "vector_paths": len(page.get_drawings()),
        "plan": plan, "features": features, "contour_mm": contour, "page_img": page_img,
        "page_size": [page.rect.width, page.rect.height], "contour_rect": contour_rect, "contours": contours,
        "parts_info": parts_info, "expected_count": len(parts_info),
        "generated_count": len(plan["parts"]) if plan else 0,
        "warnings": warnings, "check": _chk, "missing_parts": missing_parts, "related_pages": related_pages, "thickness_dirs": thickness_dirs, "checklist": checklist, "process_reqs": process_reqs,
        "note": "零件表定件数，图示尺寸建模；表规格仅参考",
    }
