"""Bọc CSS của apps/web dưới một lớp gốc để không rò ra phần còn lại của role-a-web."""
import re, sys
SCOPE = ".momo-style-studio"
src = open(sys.argv[1], encoding="utf-8").read()
IMPORTS = re.findall(r"@import\s+url\([^)]*\)[^;]*;", src)
src = re.sub(r"@import\s+url\([^)]*\)[^;]*;", "", src)
src = re.sub(r"/\*.*?\*/", lambda m: m.group(0) if "{" not in m.group(0) and "}" not in m.group(0) else "", src, flags=re.S)

def blocks(text):
    """Tách các khối cấp cao nhất: (prelude, body) hoặc ('@stmt', ';')."""
    i, n, out = 0, len(text), []
    while i < n:
        j = i
        while j < n and text[j] not in "{;": j += 1
        if j >= n: break
        prelude = text[i:j].strip()
        if text[j] == ";":
            out.append((prelude + ";", None)); i = j + 1; continue
        depth, k = 1, j + 1
        while k < n and depth:
            if text[k] == "{": depth += 1
            elif text[k] == "}": depth -= 1
            k += 1
        out.append((prelude, text[j + 1:k - 1])); i = k
    return out

def scope_sel(sel):
    s = sel.strip()
    if s in (":root", "html", "body"): return SCOPE
    if s == "*": return f"{SCOPE}, {SCOPE} *"
    if s.startswith("html ") or s.startswith("body "): s = s.split(" ", 1)[1]
    return f"{SCOPE} {s}"

def render(text, depth=0):
    out = []
    for prelude, body in blocks(text):
        comments = re.findall(r"/\*.*?\*/", prelude, flags=re.S)
        prelude = re.sub(r"/\*.*?\*/", "", prelude, flags=re.S).strip()
        if body is None:
            out.append(prelude); continue
        if prelude.startswith("@keyframes") or prelude.startswith("@font-face"):
            out.append(f"{prelude} {{{body}}}")
        elif prelude.startswith("@media") or prelude.startswith("@supports") or prelude.startswith("@container"):
            out.append(f"{prelude} {{\n{render(body, depth + 1)}\n}}")
        elif prelude.startswith("@"):
            out.append(f"{prelude} {{{body}}}")
        else:
            sels = ", ".join(dict.fromkeys(x for p in prelude.split(",") for x in [scope_sel(p)]))
            out.append("".join(c + "\n" for c in comments) + f"{sels} {{{body}}}")
    return "\n\n".join(out)

result = render(src)
hdr = "/* Sinh tự động từ apps/web/src/app/globals.css bởi tools/scope_css.py — mọi rule bọc dưới .momo-style-studio\n   để CSS của Style Studio không làm vỡ trang chat. Sửa giao diện: sửa bản gốc ở apps/web rồi chạy lại script. */\n"
# @import font bị bỏ: trong bundle CSS chung nó không đứng đầu file nên trình duyệt bỏ qua → nạp bằng <link> ở StyleStudioView
open(sys.argv[2], "w", encoding="utf-8").write(hdr + "".join(f"/* (nạp bằng <link>) {i} */\n" for i in IMPORTS) + "\n" + result + "\n")
print("rules in:", src.count("{"), "| out:", result.count("{"))
