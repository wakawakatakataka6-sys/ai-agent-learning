"""DAP 图识别：标题含 DAP图 或图号含 DAP 的页；提取装配节点与流向。"""
import re
import fitz

STAGES = ["手工小组", "子分段", "中组立", "分段"]

def classify_pages(pdf_bytes):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    out = []
    for i, page in enumerate(doc):
        text = page.get_text()
        is_dap = "DAP图" in text or bool(re.search(r"WK-\d+DAP\d*", text))
        left = "".join(b[4] for b in page.get_text("blocks") if b[0] < 90)
        stage = next((s for s in STAGES if s in left), None) or next((s for s in STAGES if s in text), None)
        nodes = []
        for m in re.finditer(r"-([A-Z0-9]+)\s*\(([A-Z0-9]+)\)\s*(?:\(重量：([\d\.]+)KG\))?\s*(?:\(长宽高：([\d\.]+)mm,([\d\.]+)mm,([\d\.]+)mm\s*\))?", text):
            nodes.append({"name": m.group(1), "flow": m.group(2),
                          "weight_kg": float(m.group(3)) if m.group(3) else None,
                          "lwh_mm": [float(m.group(4)), float(m.group(5)), float(m.group(6))] if m.group(4) else None})
        out.append({"page": i + 1, "is_dap": is_dap, "stage": stage if is_dap else None,
                    "nodes": nodes if is_dap else []})
    return out

def parse_tree(pdf_bytes):
    """装配树页：层级/流向/重量/重心 -> 父子约束。"""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    nodes = []
    for page in doc:
        text = page.get_text()
        if "ASSEMBLY ID" not in text:
            continue
        for line in text.splitlines():
            m = re.match(r"\s*(\d+)\s+([A-Z0-9]+)\\([A-Z0-9]+)(?:__Pg\.([\d、]+))?\s+([\d\.]+)\s+([\d\.]+)\s+(FR\d+[+-]?\d*)\s+(\d+)\s+(\d+)", line)
            if m:
                nodes.append({"level": int(m.group(1)), "name": m.group(2), "flow": m.group(3),
                              "pages": m.group(4), "weight_kg": float(m.group(5)),
                              "cog": {"x": m.group(7), "y": int(m.group(8)), "z": int(m.group(9))}})
    return nodes

def build_constraints(pdf_bytes):
    """推理装配约束：父子包含 + 流向阶段顺序 + 重心定位 + DAP节点长宽高。"""
    nodes = parse_tree(pdf_bytes)
    lwh = {}
    for pg in classify_pages(pdf_bytes):
        for n in pg["nodes"]:
            if n.get("lwh_mm"):
                lwh[n["name"]] = n["lwh_mm"]
    for n in nodes:
        if n["name"] in lwh:
            n["lwh_mm"] = lwh[n["name"]]
    constraints, stack = [], []
    for n in nodes:
        while stack and stack[-1]["level"] >= n["level"]:
            stack.pop()
        if stack:
            constraints.append({"type": "assemble_into", "child": n["name"], "parent": stack[-1]["name"],
                                "flow": n["flow"], "cog": n["cog"], "weight_kg": n["weight_kg"]})
        stack.append(n)
    return {"nodes": nodes, "constraints": constraints}
