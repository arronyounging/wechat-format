---
name: wechat-format
version: "2.0.0"
description: >
  将 Markdown 文章转为微信公众号精美排版 HTML。支持 4 套主题（墨石/霓虹黄昏/
  寰宇紫/松烟）、章节卡片、知识盒、立论开篇、高亮框、箭头列表、CSS 表格等 36 种组件。
  Convert Markdown articles to beautifully formatted WeChat-compatible HTML.
  use when user says "排版公众号文章", "wechat format", "微信排版",
  "公众号排版", "format for wechat", "转微信格式"
user-invokable: true
argument-hint: "[markdown-file] [--theme inkstone|neondusk|cosmiclavender|pineink|custom.json]"
metadata:
  author: arronyounging
  tags:
    - wechat
    - formatting
    - publishing
---

# WeChat Article Formatter

Markdown → WeChat Official Account HTML, ready to paste into the mp.weixin.qq.com editor.

**Division of labor (v2):**

- **You (Claude) make the editorial calls** — which theme fits the article, where a
  knowledge aside, core-thesis box or quote box helps the reader, whether the opening
  deserves a manifesto. You express these as `:::fence` markers in a layout copy of the
  Markdown. You never rewrite the author's words.
- **`scripts/render.py` does the typesetting** — deterministic, fast, standard-library
  Python. Same input → same HTML. It also guarantees the text was not changed and runs
  the pre-publish checks.

Never hand-write the article HTML when the script is available: long articles produce
100k+ characters of inline-styled HTML, which is slow and risks silently dropping or
altering text.

## Workflow

### 1. Read and decide

1. Read the Markdown file. If no path was given, ask for it.
2. Pick the theme (user's `--theme` > frontmatter `theme` > your recommendation):

| Theme | Use for |
|-------|---------|
| `inkstone` 墨石 (default) | Translations, essays, craft/design pieces |
| `neondusk` 霓虹黄昏 | Product launches, dev tools, technical announcements |
| `cosmiclavender` 寰宇紫 | Deep analysis, company teardowns, AI research commentary — auto-numbered sections, first-sentence highlight, purple bold |
| `pineink` 松烟 | Literary tech essays, philosophical longform (8k+ chars) — sage chapter marks, 0.1em spacing |
| `path/to/theme.json` | Custom: copy a JSON block from `references/themes.md`; add `"base": "cosmiclavender"` or `"pineink"` to inherit that theme's signature components |

   If you recommend a theme the user didn't ask for, say why in one line.

### 2. Layout pass (optional, recommended for 2k+ char articles)

Copy the source to `{stem}.layout.md` next to it and add layout markers. **Allowed edits:**

- Insert `:::fence` open/close lines around existing paragraphs (see the fence table below)
- Add `==…==` around an existing sentence to give it a marker-pen highlight
- Add or change frontmatter (`theme`, `digest`, `source`, …)

**Not allowed:** adding, deleting, reordering or rewording any body text. The script's
`--original` check rejects the layout copy if the text differs.

Pacing rules that make the layout feel orchestrated, not decorated:

- One knowledge aside per ~800–1500 characters of body text; never two in a row
- Pine Ink manifesto opener (`:::manifesto`, or the first `>` quote before any `##`): at most once
- Cosmic Lavender: a whole paragraph wrapped in `**…**` already becomes a core-thesis box — don't stack more boxes around it
- Skip the layout pass when the article already has fences, or the user asks for a straight conversion

### 3. Render

`{skill_dir}` is the folder containing this SKILL.md (usually `~/.claude/skills/wechat-format`;
other agents install it elsewhere — resolve it, don't assume).

```bash
python3 {skill_dir}/scripts/render.py {stem}.layout.md --original {stem}.md --open
# no layout pass:
python3 {skill_dir}/scripts/render.py {stem}.md --open
```

Add `--theme <name>` to override. Outputs, next to the Markdown file:

- `{stem}-wechat.html` — paste-ready article HTML (a `.layout` suffix is dropped from the name)
- `{stem}-preview.html` — 375px phone preview with a 复制文章 button (opened by `--open` on macOS)

The script prints a JSON summary. If it exits with `"error": "text_changed"`, your layout
copy altered the text near `original_near` / `rendered_near` — fix the layout copy and rerun.

### 4. Report

Tell the user, briefly:

- Title, theme (and why, if you chose it), structure mode, character count, reading time,
  footnote count, output paths
- **发布前检查** — every item in `checks`. For a missing `digest`, offer a ≤54-character
  digest written from the article's own sentences
- Next step: "在预览页点「复制文章」，粘贴到公众号编辑器。"

## Markdown support

Standard: `#`–`######` headings, paragraphs, `**bold**`, `***accent***`, `*italic*`,
`~~strike~~`, `==mark==`, `` `code` ``, fenced code blocks (quiet 3-color highlighting),
`>` quotes, nested `-`/`1.` lists, `- [ ]` task lists, tables with alignment, `---`,
images, links. Lines starting with `<section`, `<p`, `<img`… pass through as raw HTML.

Links: `mp.weixin.qq.com` links stay clickable; every other link becomes a numbered
footnote listed under 参考链接 (WeChat strips external links).

A paragraph like `作者：…` right after the H1 renders as a byline.

### Fences

```
:::source [LABEL]     Source block (translation credit); or use frontmatter source/source_note/source_url
:::chapter            Chapter card. Body: label / title / subtitle (3 lines) or title / subtitle (2 lines)
:::toc  or  [TOC]     Table of contents (auto in chapter mode)
:::callout | :::tip | :::exercise | :::note    Callout box
:::warning | :::success                        Callout variants
:::highlight | :::important                    Highlight box (centered, primary color)
:::steps              Arrow list; items "**Title** description" or "Title：description"
:::aside              Knowledge aside ("你知道吗"). First line = title; blank line = paragraph break
:::quote              Quote box (Cosmic Lavender asymmetric box)
:::lead               Vertical-rail lead paragraph (Cosmic Lavender)
:::thesis             Whole paragraph with marker-pen highlight
:::manifesto          Opening thesis block (Pine Ink; highlight box elsewhere)
:::byline             Byline lines, e.g. "✏️ 作者: Arron"
:::label [TEXT]       Pill + rule; directly before a ### in Cosmic Lavender → inline pill heading
:::section NN         Force section number NN (Cosmic Lavender)
:::softbreak          Soft divider
:::reading [TITLE]    Reading cards; each card = 3 lines: image-url / title / mp.weixin.qq.com url
:::author             Author card; first line "name · account", then bio lines
```

### Frontmatter

```yaml
---
title: 文章标题           # ≤32 chars recommended; falls back to the first H1
author: Arron            # author + account → author card at the end
account: 公众号名称
theme: inkstone          # inkstone | neondusk | cosmiclavender | pineink | /path/theme.json
source: FROM ANTHROPIC   # source block at the top
source_note: 本文翻译自…
source_url: https://…
digest: 一句话摘要        # ≤128 chars
punctuation: keep        # keep (default, untouched) | cjk (「」 quotes, full-width parens around Chinese)
reading_time: true       # false hides the "约 N 分钟阅读" caption
---
```

## What the renderer guarantees

- All CSS inline; `<section>` structure; no `<div>`, native lists/tables/blockquotes,
  `<style>`, `<script>`, CSS variables, `calc()`, `@media`, fixed/absolute positioning,
  or pseudo-elements (see `references/wechat-constraints.md`)
- `overflow-wrap:break-word`, never `word-break:break-all` — English words stay whole
- No hardcoded white backgrounds (dark-mode safe)
- Code blocks as one-line `<pre><code>` with `<br/>` and `&nbsp;` so the WeChat editor
  keeps indentation
- CJK–Latin spacing (`AI时代` → `AI 时代`); punctuation untouched unless `punctuation: cjk`
- Pre-publish checks: title length, digest, local images (break on paste), non-WeChat
  image hosts, HTML over 1 MB, text over 20,000 characters

## References

- `references/themes.md` — theme tokens (JSON blocks are read by the renderer — this is
  the single source of truth for colors, fonts and spacing) and design rationale
- `references/components.md` — visual spec for all 36 components, incl. the Cosmic
  Lavender and Pine Ink assembly rules. When changing a component, update both this
  spec and `scripts/render.py`, then run the tests
- `references/wechat-constraints.md` — what the WeChat editor strips or breaks
- `tests/test_render.py` — `python3 -m unittest discover -s tests` from the skill folder

## Fallback (no Python)

If `python3` is unavailable, render by hand following `references/components.md` and the
guarantees above, then save `{stem}-wechat.html` and inject it into
`scripts/copy-to-clipboard.html` at `<!-- ARTICLE_CONTENT_PLACEHOLDER -->` as
`{stem}-preview.html`. Warn the user that long articles are slower and less reliable
this way.

## Error handling

- **Unknown theme** — the script warns and falls back to `inkstone`
- **Unknown fence** — rendered as plain paragraphs (text is never lost), with a warning
- **Images** — local paths are flagged in checks; the user must upload them in the WeChat editor
