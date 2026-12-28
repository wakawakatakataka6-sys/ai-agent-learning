# 小组图 PDF 解析：提取组立目录与零件表（件号/规格/材质/重量）
import io
import re

from pypdf import PdfReader

PART = re.compile(r"(BAM322P-[A-Z0-9\-]+)\s+((?:FB)?[\d\.]+\*[\d\.]+\*[\d\.]+)\s+(\d+)\s*(EH36)\D{0,3}([\d\.]+)")
SPEC = re.compile(r"(FB)?([\d\.]+)\*([\d\.]+)\*([\d\.]+)")

def parse_pdf(data: bytes):
    reader = PdfReader(io.BytesIO(data))
    parts, assemblies = [], []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        for name, spec, qty, material, weight in PART.findall(text):
            m = SPEC.match(spec)
            dims = [float(m.group(2)), float(m.group(3)), float(m.group(4))] if m else []
            parts.append({"page": i + 1, "id": name, "spec": spec, "dims_mm": dims,
                          "qty": int(qty), "material": material, "weight_ref_kg": float(weight), "dims_source": "table_ref",
                          "type": "扁钢" if spec.startswith("FB") else "板件"})
    seen, uniq = set(), []
    for p in parts:
        if p["id"] not in seen:
            seen.add(p["id"]); uniq.append(p)
    components = [{"page": pg, "name": [p for p in uniq if p["page"] == pg][0]["id"].rsplit("-", 1)[0], "parts": [p for p in uniq if p["page"] == pg]} for pg in sorted({p["page"] for p in uniq})]
    per_page = {}
    for p in uniq: per_page[p["page"]] = per_page.get(p["page"], 0) + 1
    return {"pages": len(reader.pages), "parts": uniq, "components": components,
            "total_weight_ref_kg": round(sum(p["weight_ref_kg"] * p["qty"] for p in uniq), 1)}
