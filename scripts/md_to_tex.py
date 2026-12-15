#!/usr/bin/env python3
"""Minimal Markdown-to-LaTeX converter for the paper.

Handles exactly the constructs the paper uses: ATX headings, paragraphs,
unordered and ordered lists (one level), pipe tables (with an optional
``<!-- cols: a b c -->`` width hint on the preceding line), ``$...$`` and
``$$...$$`` math (passed through untouched), inline code, bold, italic,
``[text](url)`` and ``<url>`` links, and fenced code blocks. It is not a
general converter.

    python scripts/md_to_tex.py paper/backstop_bound.md paper/backstop_bound.tex
"""

from __future__ import annotations

import re
import sys

PREAMBLE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[margin=2.5cm]{geometry}
\usepackage{amsmath,amssymb}
\usepackage{longtable,array,booktabs}
\usepackage[hidelinks]{hyperref}
\usepackage{xurl}
\usepackage{enumitem}
\setlist{itemsep=2pt,topsep=4pt}
\setlength{\parindent}{0pt}
\setlength{\parskip}{6pt}
\renewcommand{\arraystretch}{1.15}
\emergencystretch=5em
\begin{document}
"""

SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_",
           "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
           "$": r"\$", "<": r"\textless{}", ">": r"\textgreater{}"}


def esc(text: str) -> str:
    """Escape TeX specials and turn straight double quotes into TeX quotes: a
    quote opens when it follows the start of the fragment, a space or an
    opening bracket and is followed by a non-space character."""
    out = []
    for i, ch in enumerate(text):
        if ch == '"':
            prev = text[i - 1] if i else " "
            nxt = text[i + 1] if i + 1 < len(text) else " "
            out.append("``" if (prev.isspace() or prev in "([") and not nxt.isspace() else "''")
        else:
            out.append(SPECIAL.get(ch, ch))
    return "".join(out)


def esc_url(u: str) -> str:
    return u.replace("%", r"\%").replace("#", r"\#").replace("_", r"\_").replace("&", r"\&")


TOKEN = re.compile(
    r"(\$[^$\n]+\$)"                      # inline math
    r"|(`[^`\n]+`)"                       # inline code
    r"|\[([^\]\n]+)\]\((https?://[^)\s]+)\)"   # [text](url)
    r"|<(https?://[^>\s]+)>"              # <url>
    r"|\*\*([^*\n]+)\*\*"                 # bold
    r"|\*([^*\n]+)\*"                     # italic
)


def inline(text: str) -> str:
    out, pos = [], 0
    for m in TOKEN.finditer(text):
        out.append(esc(text[pos:m.start()]))
        math, code, ltext, lurl, aurl, bold, ital = m.groups()
        if math:
            out.append(math)
        elif code:
            # paths and identifiers may break after a slash or an underscore
            body = esc(code[1:-1]).replace("/", "/\\allowbreak{}").replace("\\_", "\\_\\allowbreak{}")
            out.append(r"\texttt{" + body + "}")
        elif lurl:
            out.append(r"\href{" + esc_url(lurl) + "}{" + inline(ltext) + "}")
        elif aurl:
            out.append(r"\url{" + aurl + "}")
        elif bold:
            out.append(r"\textbf{" + inline(bold) + "}")
        elif ital:
            out.append(r"\emph{" + inline(ital) + "}")
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


def table(rows: list[str], hint: list[float] | None) -> list[str]:
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    header, body = cells[0], cells[2:]
    n = len(header)
    widths = hint if hint and len(hint) == n else [1.0 / n] * n
    wide = n >= 8
    scale = 0.96 - (0.012 if wide else 0.02) * n
    spec = "".join(r">{\raggedright\arraybackslash}p{%.3f\textwidth}" % (wd * scale) for wd in widths)
    size = r"{\footnotesize\setlength{\tabcolsep}{3pt}" if wide else r"{\small"
    out = [size, r"\begin{longtable}{" + spec + "}", r"\toprule",
           " & ".join(r"\textbf{" + inline(c) + "}" for c in header) + r" \\", r"\midrule", r"\endhead"]
    for r in body:
        r = (r + [""] * n)[:n]
        out.append(" & ".join(inline(c) for c in r) + r" \\")
    out += [r"\bottomrule", r"\end{longtable}", "}"]
    return out


def convert(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = [PREAMBLE]
    i, n = 0, len(lines)
    para: list[str] = []
    hint = None
    title_done = False

    def flush():
        if para:
            out.append(inline(" ".join(s.strip() for s in para)))
            out.append("")
            para.clear()

    while i < n:
        ln = lines[i]
        st = ln.strip()
        if st.startswith("<!-- cols:"):
            flush()
            hint = [float(x) for x in st[len("<!-- cols:"):-3].split()]
            i += 1
            continue
        if st.startswith("<!--"):
            flush()
            while "-->" not in lines[i]:
                i += 1
            i += 1
            continue
        if st.startswith("```"):
            flush()
            j = i + 1
            block = []
            while j < n and not lines[j].strip().startswith("```"):
                block.append(lines[j])
                j += 1
            out += [r"{\footnotesize", r"\begin{verbatim}"] + block + [r"\end{verbatim}", "}", ""]
            i = j + 1
            continue
        if st == "$$":
            flush()
            j = i + 1
            block = []
            while j < n and lines[j].strip() != "$$":
                block.append(lines[j])
                j += 1
            out += [r"\["] + block + [r"\]", ""]
            i = j + 1
            continue
        if st.startswith("#"):
            flush()
            level = len(st) - len(st.lstrip("#"))
            text = st[level:].strip()
            if level == 1 and not title_done:
                out += [r"\begin{center}{\LARGE\bfseries " + inline(text) + r"\par}\end{center}", ""]
                title_done = True
            else:
                text = re.sub(r"^\d+(\.\d+)*\.?\s+", "", text)       # LaTeX numbers sections itself
                cmd = {2: "section", 3: "subsection", 4: "subsubsection"}[level]
                star = "*" if text.lower() == "abstract" else ""
                out += ["\\" + cmd + star + "{" + inline(text) + "}", ""]
            i += 1
            continue
        if st.startswith("|"):
            flush()
            j = i
            while j < n and lines[j].strip().startswith("|"):
                j += 1
            out += table(lines[i:j], hint) + [""]
            hint = None
            i = j
            continue
        m_ul = re.match(r"^(\s*)- (.*)", ln)
        m_ol = re.match(r"^(\s*)\d+\. (.*)", ln)
        if m_ul or m_ol:
            flush()
            env = "itemize" if m_ul else "enumerate"
            pat = r"^\s*- (.*)" if m_ul else r"^\s*\d+\. (.*)"
            items: list[list[str]] = []
            j = i
            while j < n:
                mm = re.match(pat, lines[j])
                if mm:
                    items.append([mm.group(1)])
                elif lines[j].strip() == "$$" and items:
                    k = j + 1
                    blk = []
                    while k < n and lines[k].strip() != "$$":
                        blk.append(lines[k])
                        k += 1
                    items[-1].append("\x00" + "\n".join(blk))
                    j = k
                elif lines[j].strip() and lines[j].startswith(" ") and items:
                    items[-1].append(lines[j].strip())
                else:
                    break
                j += 1
            out.append(r"\begin{" + env + "}")
            for it in items:
                buf, parts = [], []
                for piece in it:
                    if piece.startswith("\x00"):
                        if buf:
                            parts.append(inline(" ".join(buf)))
                            buf = []
                        parts.append("\\[\n" + piece[1:] + "\n\\]")
                    else:
                        buf.append(piece)
                if buf:
                    parts.append(inline(" ".join(buf)))
                out.append(r"\item " + "\n".join(parts))
            out += [r"\end{" + env + "}", ""]
            i = j
            continue
        if not st:
            flush()
            i += 1
            continue
        para.append(ln)
        i += 1
    flush()
    out.append(r"\end{document}")
    return "\n".join(out) + "\n"


def main() -> int:
    src, dst = sys.argv[1], sys.argv[2]
    with open(src, encoding="utf-8") as f:
        tex = convert(f.read())
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(tex)
    return 0


if __name__ == "__main__":
    sys.exit(main())
