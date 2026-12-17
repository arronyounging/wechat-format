#!/usr/bin/env python3
"""wechat-format renderer — Markdown → WeChat Official Account HTML.

Deterministic: the same Markdown + theme always produces the same HTML, and the
article text is never rewritten (only CJK–Latin spacing and, when opted in,
punctuation normalization are applied).

Usage:
    python3 scripts/render.py article.md [--theme inkstone|neondusk|cosmiclavender|pineink|path.json]
                                         [--original source.md] [--out-dir DIR] [--open]

Writes {stem}-wechat.html (paste-ready article) and {stem}-preview.html (phone
preview with copy button) next to the Markdown file, then prints a JSON summary
(stats + pre-publish checks) to stdout.

Standard library only. Python 3.9+.
"""
import argparse
import html
import json
import math
import re
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
THEMES_MD = SKILL_DIR / "references" / "themes.md"
PREVIEW_TEMPLATE = SKILL_DIR / "scripts" / "copy-to-clipboard.html"

THEME_KEYS = {
    "inkstone": "Ink Stone",
    "neondusk": "Neon Dusk",
    "cosmiclavender": "Cosmic Lavender",
    "pineink": "Pine Ink",
}
VARIANT_OF = {"inkstone": "classic", "neondusk": "classic",
              "cosmiclavender": "lavender", "pineink": "pine"}

CJK = r"⺀-⻿⼀-⿟぀-ゟ゠-ヿ㄀-ㄯ㈀-㋿㐀-䶿一-鿿豈-﫿"
PH_OPEN, PH_CLOSE = "", ""  # inline placeholder delimiters (private use)

CL_NO_NUMBER = {"tl;dr", "目录", "参考链接", "关于作者", "写在最后", "先说结论"}


# ───────────────────────────── themes ─────────────────────────────

def load_theme(name_or_path):
    """Return (key, variant, tokens). Built-in themes are read from themes.md so
    the docs stay the single source of truth."""
    p = Path(name_or_path).expanduser()
    if name_or_path.endswith(".json") and p.exists():
        tokens = json.loads(p.read_text(encoding="utf-8"))
        base = tokens.get("base", "inkstone")
        variant = VARIANT_OF.get(base, "classic")
        merged = _builtin(base)
        for group in ("colors", "typography", "spacing"):
            merged[group].update(tokens.get(group, {}))
        merged["name"] = tokens.get("name", p.stem)
        return "custom", variant, merged
    key = name_or_path.lower().replace("-", "").replace("_", "").replace(" ", "")
    if key not in THEME_KEYS:
        print(f"[wechat-format] unknown theme '{name_or_path}', falling back to inkstone",
              file=sys.stderr)
        key = "inkstone"
    return key, VARIANT_OF[key], _builtin(key)


def _builtin(key):
    text = THEMES_MD.read_text(encoding="utf-8")
    for block in re.findall(r"```json\n(.*?)\n```", text, re.S):
        data = json.loads(block)
        if THEME_KEYS[key] in data.get("name", ""):
            return data
    raise SystemExit(f"theme '{key}' not found in {THEMES_MD}")


# ─────────────────────────── frontmatter ──────────────────────────

def split_frontmatter(md):
    meta = {}
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n", md, re.S)
    if not m:
        return meta, md
    for line in m.group(1).splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        k, v = line.split(":", 1)
        v = re.sub(r"\s+#.*$", "", v).strip().strip("'\"")
        meta[k.strip()] = v
    return meta, md[m.end():]


# ───────────────────────────── blocks ─────────────────────────────

RE_FENCE_OPEN = re.compile(r"^:::\s*([A-Za-z][\w-]*)\s*(.*?)\s*$")
RE_CODE_OPEN = re.compile(r"^(\s*)(```+|~~~+)\s*([\w+#.-]*)")
RE_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
RE_HR = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
RE_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
RE_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
RE_IMAGE_ONLY = re.compile(r"^!\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)$")
RE_BYLINE = re.compile(r"^(作者|文|撰文|编辑|翻译|译者|排版|By|Author)\s*[：:|｜]", re.I)
RE_HTML_BLOCK = re.compile(r"^\s*<(section|p|img|figure|span|strong|br|h[1-6])\b", re.I)


def parse_blocks(md):
    lines = md.replace("\r\n", "\n").replace("\t", "    ").split("\n")
    blocks, i, n = [], 0, len(lines)

    def starts_block(s, nxt):
        return (RE_FENCE_OPEN.match(s) or RE_CODE_OPEN.match(s) or RE_HEADING.match(s)
                or RE_HR.match(s) or s.lstrip().startswith(">") or RE_LIST.match(s)
                or (s.lstrip().startswith("|") and nxt is not None and RE_TABLE_SEP.match(nxt)))

    while i < n:
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        m = RE_FENCE_OPEN.match(s)
        if m:
            kind, arg, body = m.group(1).lower(), m.group(2), []
            i += 1
            while i < n and lines[i].strip() != ":::":
                body.append(lines[i])
                i += 1
            i += 1
            blocks.append({"t": "fence", "kind": kind, "arg": arg, "lines": body})
            continue
        m = RE_CODE_OPEN.match(line)
        if m:
            fence, lang, body = m.group(2), m.group(3).lower(), []
            i += 1
            while i < n and not lines[i].strip().startswith(fence):
                body.append(lines[i])
                i += 1
            i += 1
            blocks.append({"t": "code", "lang": lang, "text": "\n".join(body)})
            continue
        m = RE_HEADING.match(s)
        if m:
            blocks.append({"t": "h", "level": len(m.group(1)), "text": m.group(2)})
            i += 1
            continue
        if RE_HR.match(s):
            blocks.append({"t": "hr"})
            i += 1
            continue
        if s.upper() == "[TOC]":
            blocks.append({"t": "fence", "kind": "toc", "arg": "", "lines": []})
            i += 1
            continue
        if s.startswith(">"):
            body = []
            while i < n and lines[i].strip().startswith(">"):
                body.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            blocks.append({"t": "quote", "lines": body})
            continue
        if s.startswith("|") and i + 1 < n and RE_TABLE_SEP.match(lines[i + 1]):
            rows = [_cells(line)]
            aligns = [_align(c) for c in _cells(lines[i + 1])]
            i += 2
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            blocks.append({"t": "table", "rows": rows, "aligns": aligns})
            continue
        if RE_LIST.match(line):
            items = []
            while i < n:
                cur = lines[i]
                lm = RE_LIST.match(cur)
                if lm:
                    items.append({"indent": len(lm.group(1)), "ordered": lm.group(2)[0].isdigit(),
                                  "num": lm.group(2).rstrip(".)"), "text": lm.group(3)})
                    i += 1
                elif cur.strip() and cur.startswith("  ") and items:
                    items[-1]["text"] += _join(items[-1]["text"], cur.strip())
                    i += 1
                elif not cur.strip() and i + 1 < n and RE_LIST.match(lines[i + 1]):
                    i += 1
                else:
                    break
            blocks.append({"t": "list", "items": items})
            continue
        if RE_HTML_BLOCK.match(line):
            body = []
            while i < n and lines[i].strip():
                body.append(lines[i])
                i += 1
            blocks.append({"t": "html", "text": "\n".join(body)})
            continue
        # paragraph
        body = [line]
        i += 1
        while i < n and lines[i].strip() and not starts_block(lines[i], lines[i + 1] if i + 1 < n else None):
            body.append(lines[i])
            i += 1
        text = ""
        for ln in body:
            hard = ln.endswith("  ") or ln.rstrip().endswith("\\")
            piece = ln.strip().rstrip("\\")
            text += _join(text, piece) if text and not text.endswith("<br/>") else piece
            if hard:
                text += "<br/>"
        text = re.sub(r"(<br/>)+$", "", text)
        im = RE_IMAGE_ONLY.match(text.strip())
        if im:
            blocks.append({"t": "image", "alt": im.group(1), "src": im.group(2)})
        else:
            blocks.append({"t": "p", "text": text})
    return blocks


def _join(prev, nxt):
    """Join soft-wrapped lines: no space between CJK, a space between Latin words."""
    if not prev or not nxt:
        return nxt
    if re.search(f"[{CJK}＀-￯　-〿]$", prev) or re.match(f"[{CJK}＀-￯　-〿]", nxt):
        return nxt
    return " " + nxt


def _cells(row):
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", row)]


def _align(c):
    c = c.strip()
    if c.startswith(":") and c.endswith(":"):
        return "center"
    if c.endswith(":"):
        return "right"
    return "left"


# ─────────────────────────── renderer ─────────────────────────────

class Renderer:
    def __init__(self, key, variant, theme, meta):
        self.key, self.v, self.meta = key, variant, meta
        self.c, self.ty, self.sp = theme["colors"], theme["typography"], theme["spacing"]
        self.theme_name = theme.get("name", key)
        self.footnotes = []  # (label, url)
        self.cjk_punct = meta.get("punctuation", "keep").lower() == "cjk"
        self.h2_count = 0
        self.chapter_count = 0
        self.thesis_pending = False
        self.pending_label = None
        self.first_pine_chapter = True
        self.pine_quote_seen = False
        self.seen_h2 = False
        self.headings = []

    # ── style helpers ──
    @property
    def pine(self):
        return self.v == "pine"

    @property
    def lav(self):
        return self.v == "lavender"

    def ls(self):
        return "letter-spacing:0.1em;" if self.pine else ""

    def body_font(self):
        return self.ty["body"]

    def head_font(self):
        return self.ty["heading"]

    def eng_font(self):
        return self.ty.get("english", self.ty["heading"])

    def body_lh(self):
        if self.pine:
            return self.ty.get("bodyLineHeightPx", "26px")
        return self.ty["bodyLineHeight"]

    def pad(self):
        return self.sp["contentPadding"]

    def wrap_text(self):
        return "overflow-wrap:break-word;"

    # ── inline ──
    def inline(self, text, ctx="body"):
        """Render inline Markdown. ctx: body | container | heading | caption."""
        slots = []

        def stash(html_str):
            slots.append(html_str)
            return f"{PH_OPEN}{len(slots) - 1}{PH_CLOSE}"

        # 1. inline code
        def code_sub(m):
            code = html.escape(m.group(2), quote=False)
            return stash(f'<code style="font-family:{self.ty["code"]};font-size:{self.ty["codeSize"]};'
                         f'color:{self.c["codeText"]};background:{self.c["codeBg"]};padding:1px 5px;'
                         f'border-radius:{self.sp["codeRadius"]};{self.ls()}{self.wrap_text()}">{code}</code>')
        text = re.sub(r"(`+)(.+?)\1", code_sub, text)

        # 2. raw <br> passthrough
        text = re.sub(r"<br\s*/?>", lambda m: stash("<br/>"), text)

        # 3. images inside text
        def img_sub(m):
            src = html.escape(m.group(2), quote=True)
            return stash(f'<img src="{src}" alt="{html.escape(m.group(1), quote=True)}" '
                         f'style="max-width:100%;vertical-align:middle;" />')
        text = re.sub(r"!\[([^\]]*)\]\(\s*([^)\s]+)[^)]*\)", img_sub, text)

        # 4. links → footnotes (WeChat articles only allow mp.weixin.qq.com links)
        def link_sub(m):
            label, url = m.group(1), m.group(2)
            inner = self.inline(label, ctx)
            if "mp.weixin.qq.com" in url:
                return stash(f'<a href="{html.escape(url, quote=True)}" style="color:{self.c["link"]};'
                             f'text-decoration:none;border-bottom:1px solid {self.c["link"]};">{inner}</a>')
            n = self._footnote(re.sub(r"[*_`]", "", label), url)
            return stash(f'{inner}{self.sup(n)}')
        text = re.sub(r"(?<!!)\[([^\]]+)\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)", link_sub, text)

        # 5. escape, spacing, punctuation
        text = html.escape(text, quote=False)
        text = cjk_spacing(text)
        if self.cjk_punct:
            text = cjk_punctuation(text)

        # 6. emphasis
        bold_c = self.bold_color(ctx)
        text = re.sub(r"\*\*\*(.+?)\*\*\*", lambda m: (
            f'<span style="color:{self.c["primary"] if not (self.lav and ctx == "container") else self.c["heading"]};'
            f'font-weight:bold;">{m.group(1)}</span>'), text)
        text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: (
            f'<strong style="color:{bold_c};font-weight:{self.ty["boldWeight"]};">{m.group(1) or m.group(2)}</strong>'), text)
        text = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r'<em style="font-style:italic;">\1</em>', text)
        text = re.sub(r"~~(.+?)~~", r'<span style="text-decoration:line-through;">\1</span>', text)
        text = re.sub(r"==(.+?)==", lambda m: f'<span style="background-color:{self.mark_bg()};">{m.group(1)}</span>', text)

        # 7. restore
        for _ in range(3):  # nested placeholders (links containing code)
            text = re.sub(f"{PH_OPEN}(\\d+){PH_CLOSE}", lambda m: slots[int(m.group(1))], text)
        return text

    def mark_bg(self):
        if self.lav:
            return self.c["surfaceHighlight"]
        return self.c.get("primaryLight", "rgba(0,0,0,0.06)")

    def bold_color(self, ctx):
        if self.lav:
            return self.c["primary"] if ctx == "body" else self.c["heading"]
        if self.pine:
            return self.c["bold"]
        return self.c["bold"]

    def sup(self, n):
        if self.pine:
            return (f'<sup style="font-size:.7em;color:{self.c["bold"]};font-weight:bold;line-height:0;'
                    f'vertical-align:super;letter-spacing:0;"><span>[{n}]</span></sup>')
        return f'<sup style="color:{self.c["primary"]};font-size:11px;line-height:0;">[{n}]</sup>'

    def _footnote(self, label, url):
        for idx, (_, u) in enumerate(self.footnotes):
            if u == url:
                return idx + 1
        self.footnotes.append((label, url))
        return len(self.footnotes)

    # ── primitives ──
    def p_style(self, size=None, color=None, align=None, margin=None):
        size = size or self.ty["bodySize"]
        color = color or self.c["text"]
        if self.pine:
            return (f"font-family:{self.body_font()};font-size:{size};color:{color};line-height:{self.body_lh()};"
                    f"letter-spacing:0.1em;margin:{margin or '20px 0'};text-align:{align or 'left'};{self.wrap_text()}")
        if self.lav:
            return (f"font-family:{self.body_font()};font-size:{size};color:{color};line-height:2;"
                    f"font-weight:300;margin:{margin or '0'};text-align:{align or 'justify'};{self.wrap_text()}")
        return (f"font-family:{self.body_font()};font-size:{size};color:{color};line-height:{self.body_lh()};"
                f"margin:{margin or '0 0 ' + self.sp['paragraphGap']};text-align:{align or 'justify'};{self.wrap_text()}")

    BLANK = '<p style="margin:0;"><br></p>'

    def para(self, inner, align=None):
        if self.lav:
            return f'<p style="{self.p_style(align=align)}">{inner}</p>{self.BLANK}'
        return f'<p style="{self.p_style(align=align)}">{inner}</p>'

    def divider(self, color=None):
        if self.lav:
            return (f'<section style="margin:24px 0;"><section style="background-color:{self.c["softDivider"]};'
                    f'height:1px;box-sizing:border-box;max-width:100%;"><br></section></section>')
        col = color or self.c["divider"]
        return f'<section style="margin:20px 0;"><section style="border-top:1px solid {col};height:0;"><br></section></section>'

    def pill(self, label="", margin="24px 0 12px", rule=True, height="20px"):
        lab = ""
        if label:
            lab = (f'<span style="font-family:{self.eng_font()};font-size:14px;color:{self.c["primary"]};'
                   f'letter-spacing:1px;font-weight:600;margin:0 12px;flex:0 0 auto;">{label}</span>')
        rule_html = (f'<section style="flex:1 1 0%;background-color:{self.c["divider"]};height:1px;'
                     f'{"" if label else "margin-left:8px;"}"><br></section>') if rule else ""
        return (f'<section style="display:flex;flex-flow:row;align-items:center;margin:{margin};box-sizing:border-box;">'
                f'<section style="display:inline-block;width:6px;height:{height};background-color:{self.c["primary"]};'
                f'border-radius:30px;flex:0 0 auto;"><br></section>{lab}{rule_html}</section>')

    # ── blocks ──
    def h1(self, text):
        if self.lav:
            return (f'<h1 style="font-family:{self.head_font()};font-size:28px;font-weight:600;color:{self.c["heading"]};'
                    f'line-height:1.5;margin:16px 0 0;text-align:left;{self.wrap_text()}">{self.inline(text, "heading")}</h1>')
        return (f'<h1 style="font-family:{self.head_font()};font-size:{self.ty["h1Size"]};font-weight:700;'
                f'line-height:1.4;color:{self.c["heading"] if not self.pine else self.c["primary"]};margin:8px 0 16px;'
                f'{self.ls()}{self.wrap_text()}">{self.inline(text, "heading")}</h1>')

    def h2(self, text, forced_number=None):
        self.headings.append(text)
        if self.lav:
            return self._lav_h2(text, forced_number)
        if self.pine:
            margin = "40px auto 40px auto" if self.first_pine_chapter else "80px auto 40px auto"
            self.first_pine_chapter = False
            return (f'<section style="display:block;line-height:1.5;font-size:{self.ty["h2Size"]};font-family:{self.head_font()};'
                    f'font-weight:bold;margin:{margin};width:fit-content;color:{self.c["primary"]};text-align:center;'
                    f'padding:0 1em;border-bottom:{self.sp.get("chapterUnderlineWidth", "8px")} solid {self.c["primary"]};'
                    f'letter-spacing:0.1em;{self.wrap_text()}"><span>{self.inline(text, "heading")}</span></section>')
        return (f'<h2 style="font-family:{self.head_font()};font-size:{self.ty["h2Size"]};font-weight:700;line-height:1.4;'
                f'color:{self.c["primary"]};margin:{self.sp["headingMarginTop"]} 0 {self.sp["headingMarginBottom"]};'
                f'{self.wrap_text()}">{self.inline(text, "heading")}</h2>')

    def _lav_h2(self, text, forced_number):
        plain = re.sub(r"[*_`]", "", text).strip()
        title = (f'<section style="text-align:left;font-size:30px;font-family:{self.head_font()};font-weight:300;'
                 f'margin:0 0 32px;line-height:1.4;"><p style="margin:0;padding:0;">'
                 f'<strong style="font-weight:600;color:{self.c["heading"]};">{self.inline(text, "heading")}</strong></p></section>')
        if forced_number is None and (plain.lower() in CL_NO_NUMBER or plain.startswith("结语")):
            label = "EPILOGUE" if plain.startswith("结语") else plain.upper()
            if plain.startswith("结语"):
                return self.pill("EPILOGUE", margin="56px 0 16px", height="24px") + title
            return self.pill(label, margin="48px 0 20px", height="22px")
        self.h2_count += 1
        num = forced_number if forced_number is not None else f"{self.h2_count:02d}"
        # the big serial already numbers the section — drop "一、" / "1." style prefixes
        stripped_prefix = re.sub(r"^\s*([一二三四五六七八九十百]+、|\d{1,2}[.、]\s*|第[一二三四五六七八九十百\d]+[章节部分]+[：:、\s]+)", "", text)
        if stripped_prefix.strip():
            text = stripped_prefix
        title = (f'<section style="text-align:left;font-size:30px;font-family:{self.head_font()};font-weight:300;'
                 f'margin:0 0 32px;line-height:1.4;"><p style="margin:0;padding:0;">'
                 f'<strong style="font-weight:600;color:{self.c["heading"]};">{self.inline(text, "heading")}</strong></p></section>')
        self.thesis_pending = True
        # fixed line-height (not 0): a zero-height line lets the 55px serial overlap the title
        mark = (f'<section style="text-align:left;box-sizing:border-box;margin:48px 0 12px;">'
                f'<p style="white-space:normal;margin:0;padding:0;line-height:1.1;"><span style="font-size:55px;'
                f'color:{self.c["primary"]};font-family:{self.eng_font()};line-height:1.1;"><strong>{num}.</strong></span></p>'
                f'</section>')
        return mark + title

    def h3(self, text, label=None):
        if self.lav:
            if label is not None:
                lab = (f'<span style="font-family:{self.eng_font()};font-size:14px;color:{self.c["primary"]};letter-spacing:1px;'
                       f'font-weight:600;margin:0 10px 0 12px;flex:0 0 auto;">{html.escape(label)}</span>') if label else \
                    '<span style="display:inline-block;width:12px;flex:0 0 auto;"></span>'
                return (f'<section style="display:flex;flex-flow:row;align-items:center;margin:32px 0 16px;box-sizing:border-box;">'
                        f'<section style="display:inline-block;width:6px;height:20px;background-color:{self.c["primary"]};'
                        f'border-radius:30px;flex:0 0 auto;"><br></section>{lab}'
                        f'<span style="font-size:{self.ty["h3Size"]};font-family:{self.head_font()};font-weight:600;'
                        f'color:{self.c["heading"]};line-height:1.5;flex:1 1 0%;">{self.inline(text, "heading")}</span></section>')
            return (f'<section style="text-align:left;font-size:{self.ty["h3Size"]};font-family:{self.head_font()};'
                    f'margin:24px 0 12px;color:{self.c["heading"]};line-height:1.6;"><p style="margin:0;padding:0;">'
                    f'<strong style="font-weight:600;">{self.inline(text, "heading")}</strong></p></section>')
        if self.pine:
            return (f'<h3 style="font-family:{self.head_font()};font-size:{self.ty["h3Size"]};font-weight:600;line-height:1.5;'
                    f'color:{self.c["primary"]};margin:{self.sp.get("h3MarginTop", "40px")} 0 {self.sp.get("h3MarginBottom", "16px")};'
                    f'letter-spacing:0.1em;{self.wrap_text()}">{self.inline(text, "heading")}</h3>')
        return (f'<h3 style="font-family:{self.head_font()};font-size:{self.ty["h3Size"]};font-weight:600;line-height:1.4;'
                f'color:{self.c["heading"]};margin:28px 0 16px;{self.wrap_text()}">'
                f'<span style="color:{self.c["primary"]};">{self.inline(text, "heading")}</span></h3>')

    def h4(self, text):
        return (f'<p style="{self.p_style(color=self.c["heading"], margin="20px 0 8px", align="left")}">'
                f'<strong style="font-weight:600;color:{self.c["heading"]};">{self.inline(text, "heading")}</strong></p>')

    def paragraph(self, text):
        stripped = text.strip()
        if self.lav and re.fullmatch(r"\*\*[^*].*?\*\*", stripped) and "**" not in stripped[2:-2]:
            self.thesis_pending = False
            return self.thesis_box(stripped[2:-2])
        if self.lav and self.thesis_pending:
            self.thesis_pending = False
            first, rest = split_first_sentence(stripped)
            inner = (f'<span style="background-color:{self.c["surfaceHighlight"]};">{self.inline(first)}</span>'
                     + self.inline(rest))
            return self.para(inner)
        return self.para(self.inline(text))

    def thesis_box(self, text):
        return (f'<section style="font-size:15px;margin:20px 0;color:{self.c["text"]};font-family:{self.body_font()};'
                f'line-height:2;background-color:#FAF8FF;border:1px solid {self.c["primary"]};border-radius:8px;'
                f'padding:14px 16px;box-sizing:border-box;text-align:justify;">'
                f'<strong style="font-weight:600;color:{self.c["heading"]};">{self.inline(text, "container")}</strong>'
                f'</section>{self.BLANK}')

    def callout(self, lines, kind="callout"):
        paras = _paragraphs(lines)
        if self.lav and kind in ("callout", "quote"):
            inner = "".join(f'<p style="white-space:normal;margin:0;padding:0;">{self.inline(p, "container")}</p>' for p in paras)
            return (f'<section style="border:1px solid {self.c["cardBorder"]};border-left:6px solid {self.c["primary"]};'
                    f'border-radius:8px;padding:14px 16px;margin:20px 0;background:transparent;box-sizing:border-box;'
                    f'font-size:15px;font-family:{self.body_font()};font-weight:300;line-height:2;color:{self.c["text"]};">{inner}</section>{self.BLANK}')
        border = {"warning": self.c["calloutWarning"], "success": self.c["calloutSuccess"]}.get(kind, self.c["primary"])
        bg = {"warning": self.c["calloutWarningBg"], "success": self.c["calloutSuccessBg"]}.get(
            kind, self.c["surfaceHighlight"] if self.pine else "rgba(255,255,255,0.12)")
        size = self.ty["bodySize"] if self.pine else "14px"
        lh = self.body_lh() if self.pine else "1.8"
        inner = "".join(
            f'<p style="font-family:{self.body_font()};font-size:{size};color:{self.c["text"]};line-height:{lh};'
            f'margin:{"0" if k == len(paras) - 1 else "0 0 8px"};{self.ls()}{self.wrap_text()}">{self.inline(p, "container")}</p>'
            for k, p in enumerate(paras))
        return (f'<section style="background:{bg};border-left:3px solid {border};padding:{self.sp["calloutPadding"]};'
                f'margin:{"20px 0" if self.pine else "0 0 14px"};border-radius:0 6px 6px 0;">{inner}</section>')

    def manifesto(self, lines):
        text = " ".join(l.strip() for l in lines if l.strip())
        text = re.sub(r"^\*\*(.*)\*\*$", r"\1", text)
        return (f'<section style="line-height:26px;text-align:left;display:block;overflow:auto;padding:10px 16px;margin:20px 0;'
                f'border-left:3px solid {self.c["primary"]};background-color:{self.c["surfaceHighlight"]};'
                f'font-family:{self.body_font()};letter-spacing:0.1em;">'
                f'<p style="text-align:left;line-height:26px;margin:0;letter-spacing:0.1em;color:{self.c["primary"]};font-size:15px;">'
                f'<strong style="font-weight:600;color:{self.c["primary"]};{self.wrap_text()}"><span>{self.inline(text, "container")}</span></strong>'
                f'</p></section>')

    def highlight(self, lines):
        inner = "<br/>".join(self.inline(p, "container") for p in _paragraphs(lines))
        if self.lav:
            return self.thesis_box(" ".join(_paragraphs(lines)))
        return (f'<section style="background:{self.c["surfaceHighlight"]};border-radius:{self.sp["borderRadius"]};'
                f'padding:{self.sp["highlightPadding"]};margin:14px 0;">'
                f'<p style="font-family:{self.body_font()};font-size:{self.ty["bodySize"]};color:{self.c["primary"]};'
                f'line-height:{self.body_lh()};margin:0;text-align:center;{self.ls()}{self.wrap_text()}">{inner}</p></section>')

    def aside(self, lines):
        content = [l.rstrip() for l in lines]
        while content and not content[0].strip():
            content.pop(0)
        if not content:
            return ""
        title, body = content[0].strip(), content[1:]
        parts, prev_blank, has = [], False, False
        for ln in body:
            if not ln.strip():
                prev_blank = has
                continue
            if has:
                parts.append("<br/><br/>" if prev_blank else "<br/>")
            parts.append(f"<span>{self.inline(ln.strip(), 'container')}</span>")
            has, prev_blank = True, False
        body_html = "".join(parts)
        if self.lav:
            return (f'<section style="font-size:15px;white-space:normal;margin:20px 0;color:{self.c["text"]};'
                    f'font-family:{self.body_font()};font-weight:300;line-height:2;background-color:#FAF8FF;'
                    f'border:1px solid {self.c["primary"]};border-radius:8px;padding:14px 16px;box-sizing:border-box;">'
                    f'<strong style="{self.wrap_text()}font-weight:600;color:{self.c["primary"]};font-size:16px;">'
                    f'<span>{self.inline(title, "container")}</span></strong>'
                    f'{"<span><br/><br/></span>" + body_html if body_html else ""}</section>{self.BLANK}')
        bg = self.c.get("asideBg", self.c["primaryLight"])
        border = self.c.get("asideBorder", self.c["primary"])
        return (f'<section style="font-size:15px;white-space:normal;margin:20px 0;color:{self.c["text"]};'
                f'font-family:{self.body_font()};line-height:{self.body_lh()};{self.ls()}background-color:{bg};'
                f'border:1px solid {border};border-radius:8px;padding:{self.sp.get("asidePadding", "16px 20px")};">'
                f'<strong style="{self.wrap_text()}font-weight:600;color:{self.c["primary"]};">'
                f'<span>{self.inline(title, "container")}</span></strong>'
                f'{"<span><br/><br/></span>" + body_html if body_html else ""}</section>')

    def lead(self, lines):
        text = " ".join(_paragraphs(lines))
        if not self.lav:
            return self.callout(lines)
        return (f'<section style="display:flex;flex-flow:row;align-items:stretch;padding:0;margin:14px 0;box-sizing:border-box;">'
                f'<section style="display:inline-block;vertical-align:middle;flex:0 0 auto;align-self:center;">'
                f'<section style="display:inline-block;width:6px;height:75px;vertical-align:top;overflow:hidden;'
                f'background-color:{self.c["primary"]};"><br></section></section>'
                f'<section style="display:inline-block;vertical-align:middle;flex:1 1 0%;align-self:center;padding:0 13px;">'
                f'<p style="{self.p_style()}">{self.inline(text)}</p></section></section>{self.BLANK}')

    def code_block(self, code, lang):
        body = highlight_code(code, lang, self.c)
        margin = "20px 0" if self.pine else "14px 0"
        return (f'<section style="margin:{margin};"><section style="background:{self.c["codeBg"]};'
                f'border-radius:{self.sp["borderRadius"] if self.sp["borderRadius"] != "0px" else "6px"};padding:16px 20px;'
                f'overflow-x:auto;-webkit-overflow-scrolling:touch;">'
                f'<pre style="margin:0;padding:0;font-family:{self.ty["code"]};font-size:13px;color:{self.c["codeText"]};'
                f'line-height:1.6;white-space:pre-wrap;{self.wrap_text()}text-align:left;{self.ls()}">'
                f'<code style="font-family:inherit;font-size:inherit;color:inherit;background:transparent;padding:0;">'
                f'{body}</code></pre></section></section>')

    def list_block(self, items, steps=False):
        out = []
        base = min(it["indent"] for it in items) if items else 0
        counters = {}
        for k, it in enumerate(items):
            level = max(0, (it["indent"] - base) // 2)
            indent = f"padding-left:{level * 1.5}em;" if level else ""
            text = it["text"]
            task = re.match(r"^\[([ xX])\]\s+(.*)$", text)
            if steps:
                out.append(self._step(text, k == 0, k == len(items) - 1))
                continue
            if it["ordered"]:
                counters[level] = counters.get(level, 0) + 1
                for deeper in [l for l in counters if l > level]:
                    del counters[deeper]
                num = f"{counters[level]:02d}" if level == 0 else f"{counters[level]}."
                nxt_top = next((x for x in items[k + 1:] if x["indent"] - base < 2), None)
                sep = (f"border-bottom:1px solid {self.c.get('softDivider', self.c['divider']) if self.pine else self.c['divider']};"
                       if level == 0 and nxt_top is not None and nxt_top["ordered"] and not self.lav else "")
                out.append(f'<section style="padding:10px 0;{sep}{indent}"><p style="{self.p_style(margin="0", align="left")}">'
                           f'<strong style="color:{self.c["primary"] if (self.pine or self.lav) else self.c["heading"]};'
                           f'font-weight:600;margin-right:10px;">{num}</strong>{self.inline(text)}</p></section>')
                continue
            if task:
                box = "☑" if task.group(1).lower() == "x" else "☐"
                out.append(f'<section style="padding:6px 0;{indent}"><p style="{self.p_style(margin="0", align="left")}">'
                           f'<span style="color:{self.c["primary"]};margin-right:8px;">{box}</span>{self.inline(task.group(2))}</p></section>')
                continue
            if self.lav:
                out.append(f'<section style="padding:6px 0;display:flex;flex-flow:row;align-items:flex-start;{indent}">'
                           f'<section style="display:inline-block;width:{"10px" if level == 0 else "6px"};height:{"10px" if level == 0 else "6px"};'
                           f'background-color:{self.c["primary"]};border-radius:10px;flex:0 0 auto;margin-top:{"11px" if level == 0 else "13px"};'
                           f'margin-right:10px;"><br></section><section style="flex:1 1 0%;">'
                           f'<p style="{self.p_style(align="left")}">{self.inline(text)}</p></section></section>')
                continue
            dot = "●" if level == 0 else "○"
            out.append(f'<section style="padding:6px 0;{indent}"><p style="{self.p_style(margin="0", align="left")}">'
                       f'<span style="color:{self.c["primary"]};margin-right:8px;font-size:0.8em;">{dot}</span>{self.inline(text)}</p></section>')
        tail = self.BLANK if self.lav else ""
        return f'<section style="margin:{"20px 0" if self.pine else "8px 0 14px"};">{"".join(out)}</section>{tail}'

    def _step(self, text, first, last):
        m = re.match(r"^\*\*(.+?)\*\*[\s：:—-]*(.*)$", text) or re.match(r"^(.{1,24}?)[：:]\s*(.+)$", text)
        title, desc = (m.group(1), m.group(2)) if m else ("", text)
        pad = "0 0 10px" if first else ("10px 0 14px" if last else "10px 0")
        border = "" if last else f"border-bottom:1px solid {self.c['divider']};"
        t_html = (f'<strong style="color:{self.c["heading"] if not self.lav else self.c["heading"]};font-weight:600;'
                  f'margin-right:10px;">{self.inline(title, "container")}</strong>') if title else ""
        return (f'<section style="padding:{pad};{border}"><p style="{self.p_style(margin="0", align="left")}">'
                f'<span style="font-family:{self.ty["code"]};font-size:13px;color:{self.c["primary"]};margin-right:8px;">→</span>'
                f'{t_html}{self.inline(desc)}</p></section>')

    def table(self, rows, aligns):
        ncol = max(len(r) for r in rows)
        width = f"{100 / ncol:.0f}%"
        border = self.c["softDivider"] if (self.pine and "softDivider" in self.c) else self.c["divider"]
        out = [f'<section style="margin:{"20px 0" if self.pine else "14px 0"};overflow-x:auto;-webkit-overflow-scrolling:touch;">']
        for r, row in enumerate(rows):
            head = r == 0
            bg = f"background:{self.c['codeBg'] if not self.lav else '#F7F7F9'};" if head else ""
            cells = []
            for k in range(ncol):
                txt = row[k] if k < len(row) else ""
                al = aligns[k] if k < len(aligns) else "left"
                cells.append(f'<section style="display:table-cell;padding:10px 12px;vertical-align:top;width:{width};">'
                             f'<p style="font-family:{self.body_font()};font-size:{"13.5px" if head else "14px"};'
                             f'{"font-weight:600;" if head else ""}color:{self.c["heading"] if head else self.c["text"]};'
                             f'line-height:1.6;margin:0;text-align:{al};{self.ls()}{self.wrap_text()}">'
                             f'{self.inline(txt, "container")}</p></section>')
            out.append(f'<section style="display:table;width:100%;table-layout:fixed;{bg}border-bottom:1px solid {border};">'
                       f'{"".join(cells)}</section>')
        out.append("</section>")
        return "".join(out) + (self.BLANK if self.lav else "")

    def image(self, alt, src):
        radius = self.sp.get("imageRadius", "6px" if not self.lav else "4px")
        cap = ""
        if alt.strip():
            cap = (f'<p style="font-family:{self.body_font()};font-size:12px;color:{self.c["caption"]};text-align:center;'
                   f'margin:8px 0 0;line-height:1.5;{self.ls()}{self.wrap_text()}">{self.inline(alt, "caption")}</p>')
        return (f'<section style="margin:{"15px 0" if self.pine else "14px 0"};text-align:center;">'
                f'<img src="{html.escape(src, quote=True)}" alt="{html.escape(alt, quote=True)}" '
                f'style="max-width:100%;border-radius:{radius};display:block;margin:0 auto;" />{cap}</section>'
                + (self.BLANK if self.lav else ""))

    def toc(self, titles):
        if not titles or self.pine:
            return ""
        entries = []
        for k, t in enumerate(titles):
            last = k == len(titles) - 1
            entries.append(f'<section style="padding:12px 0;{"" if last else "border-bottom:1px solid " + self.c["divider"] + ";"}">'
                           f'<p style="{self.p_style(margin="0", align="left")}line-height:1.8;">'
                           f'<strong style="color:{self.c["heading"]};font-weight:600;margin-right:10px;">{k + 1:02d}</strong>'
                           f'{self.inline(t, "container")}</p></section>')
        return (f'<section style="margin:8px 0 24px;"><p style="font-family:{self.head_font()};font-size:{self.ty["h3Size"]};'
                f'font-weight:600;color:{self.c["heading"]};margin:0 0 6px;">目录</p>'
                f'<section style="border:1px solid {self.c["divider"]};border-radius:8px;padding:2px 18px;margin:8px 0;">'
                f'{"".join(entries)}</section></section>')

    def chapter_card(self, lines, arg):
        label_given, title, subtitle = chapter_parts(lines, arg)
        self.chapter_count += 1
        if self.pine:
            return self.h2(title)
        self.headings.append(title)
        palette = self.c["chapterPalette"]
        color = palette[(self.chapter_count - 1) % len(palette)]
        label = label_given or f"Chapter {self.chapter_count}"
        sub = (f'<p style="font-family:Georgia,{self.body_font()};font-size:13px;color:rgba(255,255,255,0.6);line-height:1.4;'
               f'margin:0;font-style:italic;{self.wrap_text()}">{self.inline(subtitle, "caption")}</p>') if subtitle else ""
        return (f'<section style="background:{color};border-radius:8px;padding:{self.sp["chapterPadding"]};margin:24px 0 20px;text-align:left;">'
                f'<p style="font-family:{self.ty["code"]};font-size:12px;color:rgba(255,255,255,0.75);letter-spacing:1px;margin:0 0 4px;">'
                f'{html.escape(label)}</p>'
                f'<p style="font-family:{self.head_font()};font-size:{self.ty["chapterTitleSize"] if not self.lav else "24px"};font-weight:700;'
                f'color:rgba(255,255,255,0.95);line-height:1.3;margin:0 0 6px;{self.wrap_text()}">{self.inline(title, "caption")}</p>{sub}</section>')

    def byline(self, lines):
        content = [l.strip() for l in lines if l.strip()]
        if self.pine:
            out = []
            for k, ln in enumerate(content):
                m = re.match(r"^(.*?)[:：]\s*(.+)$", ln)
                inner = (f'<span>{html.escape(m.group(1))}:&nbsp;</span><span>{self.inline(m.group(2), "caption")}</span>'
                         if m else f"<span>{self.inline(ln, 'caption')}</span>")
                pb = "padding-bottom:1em;" if k == len(content) - 1 else ""
                out.append(f'<p style="text-align:right;line-height:26px;font-family:{self.body_font()};margin:0;{pb}'
                           f'letter-spacing:0.1em;color:{self.c["text"]};font-size:15px;{self.wrap_text()}">{inner}</p>')
            return "".join(out)
        font = self.eng_font() if self.lav else self.body_font()
        size = "15px" if self.lav else "13px"
        inner = "".join(f'<p style="white-space:normal;margin:0;padding:0;"><span>{self.inline(ln, "caption")}</span></p>' for ln in content)
        return (f'<section style="text-align:left;font-size:{size};font-family:{font};line-height:2;margin:16px 0 8px;'
                f'color:{self.c["caption"]};box-sizing:border-box;">{inner}</section>')

    def reading(self, lines, header):
        cards, cur = [], []
        for ln in lines + [""]:
            if ln.strip():
                cur.append(ln.strip())
            elif cur:
                cards.append(cur)
                cur = []
        out = [self.pill(html.escape(header), margin="48px 0 20px", height="22px")] if header else []
        for card in cards:
            img = card[0] if len(card) > 0 else "_"
            title = card[1] if len(card) > 1 else ""
            url = card[2] if len(card) > 2 else ""
            if img in ("_", "-", "placeholder"):
                img_inner = (f'<section style="width:100%;height:140px;margin:0;padding:0;background-color:#F1EEFF;'
                             f'text-align:center;line-height:140px;font-size:13px;"><span style="font-family:{self.eng_font()};'
                             f'color:{self.c["primary"]};letter-spacing:3px;font-weight:600;">COVER · 封面图</span></section>')
            else:
                img_inner = (f'<img src="{html.escape(img, quote=True)}" alt="" style="display:block;width:100%;margin:0;'
                             f'padding:0;border:0;vertical-align:bottom;" />')
            is_wx = "mp.weixin.qq.com" in url
            card_html = (f'<section style="border:1px solid {self.c["cardBorder"]};border-radius:10px;overflow:hidden;'
                         f'margin:0 0 16px;background:transparent;box-sizing:border-box;font-size:0;line-height:0;">'
                         f'<section style="margin:0;padding:0;font-size:0;line-height:0;">{img_inner}</section>'
                         f'<section style="display:flex;align-items:center;justify-content:space-between;padding:14px 16px;'
                         f'margin:0;font-size:15px;line-height:1.5;"><span style="font-family:{self.body_font()};'
                         f'color:{self.c["text"]};flex:1 1 0%;font-size:15px;line-height:1.5;">{self.inline(title, "caption")}</span>'
                         f'<span style="display:inline-block;width:24px;height:24px;border-radius:12px;'
                         f'background-color:rgba(121,115,247,0.10);text-align:center;line-height:24px;color:{self.c["primary"]};'
                         f'font-size:14px;margin-left:12px;flex:0 0 auto;font-family:Georgia,serif;font-weight:600;">›</span>'
                         f'</section></section>')
            if is_wx:
                card_html = (f'<a href="{html.escape(url, quote=True)}" style="text-decoration:none;color:inherit;'
                             f'display:block;">{card_html}</a>')
            out.append(card_html)
        return "".join(out) + (self.BLANK if self.lav else "")

    def source_block(self, label, note, url, lines=None):
        parts = []
        if label:
            parts.append(f'<p style="font-family:{self.ty["code"]};font-size:12px;color:{self.c["primary"]};letter-spacing:2px;'
                         f'text-transform:uppercase;margin:0 0 8px;{self.wrap_text()}">{html.escape(label)}</p>')
        parts.append(f'<section style="border-top:1px solid {self.c["divider"]};height:0;margin:0 0 16px;"><br></section>')
        cap = f'font-family:{self.body_font()};font-size:13px;color:{self.c["caption"]};line-height:1.75;margin:0 0 6px;{self.ls()}{self.wrap_text()}'
        for ln in (lines or []):
            if ln.strip():
                parts.append(f'<p style="{cap}">{self.inline(ln.strip(), "caption")}</p>')
        if note:
            parts.append(f'<p style="{cap}">{self.inline(note, "caption")}</p>')
        if url:
            parts.append(f'<p style="{cap}">原文链接：<span style="font-family:{self.ty["code"]};font-size:12px;">'
                         f'{html.escape(url)}</span></p>')
        return f'<section style="margin:8px 0 24px;">{"".join(parts)}</section>'

    def footnote_section(self):
        if not self.footnotes:
            return ""
        if self.pine:
            rows = "".join(
                f'<p style="font-size:12px;color:#555555;line-height:1.7;margin:.3em 0;{self.wrap_text()}letter-spacing:0.1em;'
                f'font-family:{self.body_font()};"><span style="color:#222222;font-weight:bold;margin-right:4px;">[{k + 1}]</span>'
                f'<span>{html.escape(label)}：</span><span style="color:#888888;">{html.escape(url)}</span></p>'
                for k, (label, url) in enumerate(self.footnotes))
            return (f'<section style="margin:32px 0 0;"><section style="background-color:{self.c["divider"]};height:1px;"><br/></section></section>'
                    f'<section style="padding:8px 0 16px;"><p style="font-family:{self.body_font()};font-size:14px;color:#222222;'
                    f'font-weight:600;letter-spacing:0.1em;margin:0 0 12px;">参考链接</p>{rows}</section>')
        rows = "".join(
            f'<p style="font-family:{self.body_font()};font-size:13px;color:{self.c["caption"]};line-height:1.9;margin:0 0 4px;'
            f'{self.wrap_text()}"><span style="color:{self.c["primary"]};font-size:11px;margin-right:4px;">[{k + 1}]</span>'
            f'{html.escape(label)}：<span style="font-family:{self.ty["code"]};font-size:12px;color:{self.c["codeText"]};">'
            f'{html.escape(url)}</span></p>'
            for k, (label, url) in enumerate(self.footnotes))
        title_font = self.eng_font() if self.lav else self.head_font()
        return (self.divider() + f'<section style="padding:8px 0 16px;"><p style="font-family:{title_font};font-size:16px;'
                f'font-weight:600;color:{self.c["heading"]};margin:0 0 12px;">参考链接</p>{rows}</section>')

    def author_card(self, name, account, bio_lines):
        cap = f'font-family:{self.body_font()};font-size:13px;color:{self.c["caption"]};line-height:1.75;margin:0;{self.ls()}{self.wrap_text()}'
        head = " · ".join(x for x in (name, account) if x)
        bio = "".join(f'<p style="{cap}margin-top:4px;">{self.inline(b, "caption")}</p>' for b in bio_lines if b.strip())
        return self.divider() + f'<section style="padding:8px 0 32px;"><p style="{cap}">{html.escape(head)}</p>{bio}</section>'

    def reading_time_caption(self, minutes):
        return (f'<p style="font-family:{self.body_font()};font-size:12px;color:{self.c["caption"]};margin:0 0 16px;'
                f'{self.ls()}">约 {minutes} 分钟阅读</p>')

    # ── assembly ──
    def render(self, blocks):
        mode = "A" if any(b["t"] == "fence" and b["kind"] == "chapter" for b in blocks) else \
            ("B" if any(b["t"] == "h" and b["level"] in (2, 3) for b in blocks) else "C")
        body = []
        i = 0
        explicit_toc = any(b["t"] == "fence" and b["kind"] == "toc" for b in blocks)
        chapter_titles = [chapter_parts(b["lines"], b["arg"])[1] for b in blocks if b["t"] == "fence" and b["kind"] == "chapter"]
        h2_titles = [b["text"] for b in blocks if b["t"] == "h" and b["level"] == 2]
        auto_toc_done = False
        header_end = 0
        in_header = True
        while i < len(blocks):
            b = blocks[i]
            t = b["t"]
            if mode == "A" and not explicit_toc and not auto_toc_done and t == "fence" and b["kind"] == "chapter":
                body.append(self.toc(chapter_titles))
                auto_toc_done = True
            if t == "h":
                lvl = b["level"]
                if lvl == 1:
                    body.append(self.h1(b["text"]))
                elif lvl == 2:
                    self.seen_h2 = True
                    body.append(self.h2(b["text"]))
                elif lvl == 3:
                    label, self.pending_label = self.pending_label, None
                    body.append(self.h3(b["text"], label))
                else:
                    body.append(self.h4(b["text"]))
            elif t == "p" and in_header and RE_BYLINE.match(b["text"]):
                body.append(self.byline([b["text"]]))
            elif t == "p":
                body.append(self.paragraph(b["text"]))
            elif t == "image":
                body.append(self.image(b["alt"], b["src"]))
            elif t == "hr":
                body.append(self.divider())
            elif t == "quote":
                if self.pine and not self.seen_h2 and not self.pine_quote_seen:
                    self.pine_quote_seen = True
                    body.append(self.manifesto(b["lines"]))
                else:
                    body.append(self.callout(b["lines"], "quote"))
            elif t == "code":
                body.append(self.code_block(b["text"], b["lang"]))
            elif t == "list":
                body.append(self.list_block(b["items"]))
            elif t == "table":
                body.append(self.table(b["rows"], b["aligns"]))
            elif t == "html":
                body.append(b["text"])
            elif t == "fence":
                body.append(self.fence(b, blocks, i, h2_titles, chapter_titles, mode))
            is_header = (t == "h" and b["level"] == 1) or (t == "p" and RE_BYLINE.match(b["text"])) or \
                (t == "fence" and b["kind"] in ("byline", "manifesto"))
            if in_header and is_header:
                header_end = len(body)
            elif in_header:
                in_header = False
            i += 1

        out = [self.outer_open()]
        inner = []
        if self.meta.get("source"):
            inner.append(self.source_block(self.meta.get("source"), self.meta.get("source_note"), self.meta.get("source_url")))
        rt = ["{{READING_TIME}}"] if self.meta.get("reading_time", "true").lower() not in ("false", "no", "off", "0") else []
        inner.extend(x for x in body[:header_end] + rt + body[header_end:] if x)
        inner.append(self.footnote_section())
        if self.meta.get("author") and self.meta.get("account") and not any(
                b["t"] == "fence" and b["kind"] == "author" for b in blocks):
            inner.append(self.author_card(self.meta["author"], self.meta["account"], [self.meta.get("bio", "")]))
        pad_v = "24px" if not self.lav else "16px"
        out.append(f'<section style="max-width:{self.sp["maxWidth"]};margin:0 auto;padding:{pad_v} {self.pad()};box-sizing:border-box;">')
        out.append("\n".join(inner))
        out.append("</section></section>")
        return "\n".join(out), mode

    def outer_open(self):
        if self.pine:
            return (f'<section style="background:{self.c["pageBg"]};padding:0;font-family:{self.body_font()};font-size:15px;'
                    f'color:{self.c["text"]};line-height:1.75;letter-spacing:0.1em;">')
        return f'<section style="background:{self.c["pageBg"]};padding:0;">'

    def fence(self, b, blocks, i, h2_titles, chapter_titles, mode):
        k, arg, lines = b["kind"], b["arg"], b["lines"]
        if k == "chapter":
            prev = next((x for x in reversed(blocks[:i]) if not (x["t"] == "fence" and x["kind"] == "toc")), None)
            prefix = self.divider() if self.chapter_count > 0 and not self.pine and not (prev and prev["t"] == "hr") else ""
            return prefix + self.chapter_card(lines, arg)
        if k == "toc":
            return self.toc(chapter_titles if mode == "A" else h2_titles)
        if k in ("callout", "tip", "exercise", "note"):
            if self.pine and not self.seen_h2 and not self.pine_quote_seen:
                self.pine_quote_seen = True
                return self.manifesto(lines)
            return self.callout(lines, "callout")
        if k in ("warning", "success"):
            return self.callout(lines, k)
        if k in ("highlight", "important"):
            return self.highlight(lines)
        if k == "steps":
            items = [{"indent": 0, "ordered": False, "num": "", "text": re.sub(r"^\s*([-*+]|\d+[.)]|→)\s*", "", l)}
                     for l in lines if l.strip()]
            return self.list_block(items, steps=True) if items else ""
        if k == "author":
            content = [l.strip() for l in lines if l.strip()]
            if not content:
                return self.author_card(self.meta.get("author", ""), self.meta.get("account", ""), [])
            return self.author_card(content[0], "", content[1:])
        if k == "source":
            content = [l for l in lines if l.strip()]
            label = arg or (content.pop(0).strip() if content else "")
            return self.source_block(label, "", "", content)
        if k == "aside":
            return self.aside(lines)
        if k == "manifesto":
            self.pine_quote_seen = True
            return self.manifesto(lines) if self.pine else self.highlight(lines)
        if k == "byline":
            return self.byline(lines)
        if k == "quote":
            return self.callout(lines, "quote")
        if k == "lead":
            return self.lead(lines)
        if k == "softbreak":
            return self.divider()
        if k == "thesis":
            text = " ".join(_paragraphs(lines))
            return self.para(f'<span style="background-color:{self.mark_bg()};">{self.inline(text)}</span>')
        if k == "label":
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            if nxt and nxt["t"] == "h" and nxt["level"] == 3 and self.lav:
                self.pending_label = arg
                return ""
            return self.pill(html.escape(arg))
        if k == "section":
            title = _first_line(lines)
            num = re.sub(r"\D", "", arg) or None
            return self._lav_h2(title, num.zfill(2) if num else None) if self.lav else self.h2(title)
        if k == "pine-chapter":
            title = _first_line(lines) or arg
            if self.pine:
                return self.h2(title)
            return self.h2(title)
        if k == "reading":
            return self.reading(lines, arg)
        # unknown fence: render content as paragraphs, keep the text
        print(f"[wechat-format] unknown fence ':::{k}' — rendered as plain paragraphs", file=sys.stderr)
        return "".join(self.paragraph(p) for p in _paragraphs(lines))


def chapter_parts(lines, arg):
    """:::chapter body → (label, title, subtitle).
    3+ lines: label / title / subtitle · 2 lines: title / subtitle · 1 line: title."""
    content = [l.strip() for l in lines if l.strip()]
    if len(content) >= 3:
        return content[0], content[1], " ".join(content[2:])
    if len(content) == 2:
        return arg, content[0], content[1]
    return arg, (content[0] if content else ""), ""


def _first_line(lines):
    for l in lines:
        if l.strip():
            return l.strip()
    return ""


def _paragraphs(lines):
    paras, cur = [], ""
    for l in lines:
        if l.strip():
            cur += _join(cur, l.strip()) if cur else l.strip()
        elif cur:
            paras.append(cur)
            cur = ""
    if cur:
        paras.append(cur)
    return paras


# ─────────────────────────── text utils ───────────────────────────

def cjk_spacing(text):
    latin = r"A-Za-z0-9"
    text = re.sub(f"([{CJK}])(\\*{{1,3}}|==|~~)?([{latin}{PH_OPEN}])", r"\1 \2\3", text)
    text = re.sub(f"([{latin}%{PH_CLOSE}])(\\*{{1,3}}|==|~~)?([{CJK}])", r"\1\2 \3", text)
    return text


def cjk_punctuation(text):
    text = re.sub(f"\"([^\"]*[{CJK}][^\"]*)\"", r"「\1」", text)
    text = re.sub(f"[“]([^”]*)[”]", r"「\1」", text)
    text = re.sub(f"\\(([^()]*[{CJK}][^()]*)\\)", r"（\1）", text)
    text = re.sub(r"\.{3,}|。{3,}|…(?!…)", "……", text)
    text = text.replace("…………", "……")
    return text


def split_first_sentence(text):
    m = re.search(r"[。！？!?](?![”」』）)])|[。！？][”」』）)]", text)
    if m:
        return text[:m.end()], text[m.end():]
    return text, ""


KEYWORDS = set("""
and as assert async await break case catch class const continue def default del do elif else enum except export
extends false final finally fn for from func function go if impl import in interface is lambda let match mod
module mut new nil none not null or package pass private protected pub public raise return self static struct
super switch this throw true try type typeof undefined use var void where while with yield True False None
""".split())
NO_HIGHLIGHT = {"", "text", "txt", "plain", "plaintext", "log", "output", "console", "sh", "bash", "shell", "zsh", "diff", "markdown", "md"}
HASH_COMMENT = {"python", "py", "ruby", "rb", "yaml", "yml", "toml", "r", "perl", "dockerfile", "makefile", "ini", "conf"}


def highlight_code(code, lang, c):
    """Escape + quiet 3-color highlighting, emitted as one line with <br/>."""
    lines = code.split("\n")
    out = []
    color_lang = lang not in NO_HIGHLIGHT
    in_block = False
    for line in lines:
        out.append(_hl_line(line, lang, c, color_lang, in_block))
        if color_lang and lang not in HASH_COMMENT:
            opens, closes = line.count("/*"), line.count("*/")
            if opens > closes:
                in_block = True
            elif closes > opens:
                in_block = False
    return "<br/>".join(out)


def _hl_line(line, lang, c, color_lang, in_block):
    lead = len(line) - len(line.lstrip(" "))
    body = line[lead:]
    prefix = "&nbsp;" * lead

    def esc(s):
        s = html.escape(s, quote=False)
        return re.sub(r" {2,}", lambda m: "&nbsp;" * len(m.group(0)), s)

    if not color_lang:
        return prefix + esc(body)
    com = f'<span style="color:{c["caption"]};">'
    if in_block:
        return prefix + com + esc(body) + "</span>"
    comment_re = r"#.*$" if lang in HASH_COMMENT else r"//.*$|/\*.*?(\*/|$)|--\s.*$" if lang in ("sql", "lua") else r"//.*$|/\*.*?(\*/|$)"
    if lang in ("css", "scss", "less"):
        comment_re = r"/\*.*?(\*/|$)"
    token_re = re.compile(f"(?P<com>{comment_re})|(?P<str>\"(?:\\\\.|[^\"\\\\])*\"|'(?:\\\\.|[^'\\\\])*'|`[^`]*`)|(?P<word>[A-Za-z_][A-Za-z0-9_]*)")
    res, pos = [], 0
    for m in token_re.finditer(body):
        res.append(esc(body[pos:m.start()]))
        tok = m.group(0)
        if m.group("com"):
            res.append(com + esc(tok) + "</span>")
        elif m.group("str"):
            res.append(f'<span style="color:{c["primary"]};">{esc(tok)}</span>')
        elif tok in KEYWORDS:
            res.append(f'<span style="color:{c["heading"]};font-weight:600;">{esc(tok)}</span>')
        else:
            res.append(esc(tok))
        pos = m.end()
    res.append(esc(body[pos:]))
    return prefix + "".join(res)


def visible_text(html_str):
    t = re.sub(r"<br\s*/?>", "\n", html_str)
    t = re.sub(r"<[^>]+>", "", t)
    return html.unescape(t)


def normalize_for_compare(md):
    """Text the author wrote, minus layout markup, for the --original guard."""
    _, body = split_frontmatter(md)
    body = re.sub(r"^:::.*$", "", body, flags=re.M)
    body = body.replace("==", "")
    return re.sub(r"\s+", "", body)


# ─────────────────────────── checks ──────────────────────────────

def prepublish_checks(meta, blocks, html_out, text_chars):
    checks = []
    title = meta.get("title", "")
    if title and len(title) > 32:
        checks.append({"level": "warn", "item": "title",
                       "msg": f"标题 {len(title)} 字，超过 32 字：草稿箱接口会拒收，信息流里也会被截断"})
    if not title:
        checks.append({"level": "info", "item": "title", "msg": "frontmatter 没有 title"})
    digest = meta.get("digest", "")
    if digest and len(digest) > 128:
        checks.append({"level": "warn", "item": "digest", "msg": f"摘要 {len(digest)} 字，超过 128 字"})
    if not digest:
        checks.append({"level": "info", "item": "digest", "msg": "没有 digest：建议补一句 ≤54 字的摘要（分享卡片可见长度）"})
    srcs = re.findall(r'<img src="([^"]+)"', html_out)
    local = sorted({s for s in srcs if not re.match(r"https?://", s)})
    if local:
        checks.append({"level": "warn", "item": "local_images",
                       "msg": "本地图片粘贴后会裂图，需在公众号编辑器里重新上传：" + "、".join(local)})
    ext_hosts = sorted({re.sub(r"^https?://([^/]+).*$", r"\1", s) for s in srcs
                        if re.match(r"https?://", s) and "mmbiz.qpic.cn" not in s})
    if ext_hosts:
        checks.append({"level": "info", "item": "external_images",
                       "msg": "外部图片通常会被公众号自动转存，有防盗链的会失败：" + "、".join(ext_hosts)})
    size = len(html_out.encode("utf-8"))
    if size > 1_000_000:
        checks.append({"level": "warn", "item": "size", "msg": f"HTML {size / 1e6:.2f} MB，超过 1 MB"})
    if text_chars > 20000:
        checks.append({"level": "warn", "item": "length", "msg": f"正文 {text_chars} 字，超过 2 万字上限"})
    return checks


# ───────────────────────────── main ──────────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser(description="Render Markdown to WeChat Official Account HTML")
    ap.add_argument("markdown")
    ap.add_argument("--theme", help="inkstone | neondusk | cosmiclavender | pineink | path/to/theme.json")
    ap.add_argument("--original", help="author's original .md; fail if the text differs (layout fences excepted)")
    ap.add_argument("--out-dir", help="output directory (default: next to the markdown file)")
    ap.add_argument("--open", action="store_true", help="open the preview page (macOS `open`)")
    args = ap.parse_args(argv)

    src = Path(args.markdown).expanduser().resolve()
    md = src.read_text(encoding="utf-8")

    if args.original:
        orig = Path(args.original).expanduser().read_text(encoding="utf-8")
        a, b = normalize_for_compare(orig), normalize_for_compare(md)
        if a != b:
            k = next((j for j in range(min(len(a), len(b))) if a[j] != b[j]), min(len(a), len(b)))
            print(json.dumps({"ok": False, "error": "text_changed",
                              "msg": "排版稿与原文的正文不一致（只允许增加 ::: 版式标记和 == 标记）",
                              "original_near": a[max(0, k - 20):k + 20], "rendered_near": b[max(0, k - 20):k + 20]},
                             ensure_ascii=False, indent=2))
            return 2

    meta, body = split_frontmatter(md)
    theme_arg = args.theme or meta.get("theme") or "inkstone"
    key, variant, theme = load_theme(theme_arg)
    blocks = parse_blocks(body)
    if not meta.get("title"):
        h1 = next((b["text"] for b in blocks if b["t"] == "h" and b["level"] == 1), "")
        if h1:
            meta["title"] = h1

    r = Renderer(key, variant, theme, meta)
    article, mode = r.render(blocks)
    text = visible_text(article.replace("{{READING_TIME}}", ""))
    cjk_chars = len(re.findall(f"[{CJK}]", text))
    words = len(re.findall(r"[A-Za-z0-9]+", text))
    chars = len(re.sub(r"\s", "", text))
    minutes = max(1, math.ceil((cjk_chars + words) / 300))
    article = article.replace("{{READING_TIME}}", r.reading_time_caption(minutes))

    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = src.stem[:-len(".layout")] if src.stem.endswith(".layout") else src.stem
    art_path = out_dir / f"{stem}-wechat.html"
    prev_path = out_dir / f"{stem}-preview.html"
    art_path.write_text(article, encoding="utf-8")

    tmpl = PREVIEW_TEMPLATE.read_text(encoding="utf-8")
    preview = tmpl.replace("<!-- ARTICLE_CONTENT_PLACEHOLDER -->", article)
    preview = preview.replace("<title>微信文章预览</title>", f"<title>{html.escape(meta.get('title', '微信文章预览'))}</title>")
    preview = preview.replace("<h1>WeChat Preview</h1>", f"<h1>{html.escape(meta.get('title', 'WeChat Preview'))[:40]}</h1>")
    preview = preview.replace('<span class="theme-tag" id="theme-tag"></span>',
                              f'<span class="theme-tag" id="theme-tag">{html.escape(r.theme_name)}</span>')
    prev_path.write_text(preview, encoding="utf-8")

    summary = {
        "ok": True,
        "title": meta.get("title", ""),
        "theme": r.theme_name,
        "mode": mode,
        "chars": chars,
        "reading_minutes": minutes,
        "footnotes": len(r.footnotes),
        "article_html": str(art_path),
        "preview_html": str(prev_path),
        "text_verified_against_original": bool(args.original),
        "checks": prepublish_checks(meta, blocks, article, chars),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.open and sys.platform == "darwin":
        subprocess.run(["open", str(prev_path)], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
