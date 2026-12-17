"""Regression tests for scripts/render.py — run: python3 -m unittest discover -s tests"""
import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import render  # noqa: E402

THEMES = ["inkstone", "neondusk", "cosmiclavender", "pineink"]

SAMPLE = """---
title: 测试文章
author: Arron
account: 测试号
---

# 测试文章

作者：Arron

## 第一节

这是Claude的API，Transformer 和 Internationalization 不应被拆开。用`npm install`安装。
详见[官方文档](https://docs.example.com/x)和[往期文章](https://mp.weixin.qq.com/s/abc)。

**整段加粗的核心论断。**

> 一段引用，**里面有加粗**。

- 第一项
  - 嵌套项
- 第二项

1. 步骤一
2. 步骤二

| 列A | 列B |
|---|:---:|
| 1 | 2 |

```python
# 注释
def hello(name):
    return f"Hi, {name}"  # 行尾注释
```

:::aside
你知道吗——这是标题？
第一行
第二行

新段落
:::

---

## 结语

![本地图](./local.png)
"""


def run(md_text, *args, original=None):
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "a.md"
        src.write_text(md_text, encoding="utf-8")
        argv = [str(src), *args]
        if original is not None:
            o = Path(d) / "orig.md"
            o.write_text(original, encoding="utf-8")
            argv += ["--original", str(o)]
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = render.main(argv)
        summary = json.loads(buf.getvalue())
        art = Path(summary["article_html"]).read_text(encoding="utf-8") if summary.get("ok") else ""
        prev = Path(summary["preview_html"]).read_text(encoding="utf-8") if summary.get("ok") else ""
        return code, summary, art, prev


class WeChatSafety(unittest.TestCase):
    def test_no_banned_constructs_any_theme(self):
        banned = re.compile(r"<(div|ul|ol|li|table|tr|td|th|blockquote|style|script)[\s>]|var\(--|calc\(|@media|"
                            r"position:\s*(fixed|absolute)|break-all|::before|::after|\{\{READING")
        for theme in THEMES:
            with self.subTest(theme=theme):
                _, s, art, _ = run(SAMPLE, "--theme", theme)
                self.assertTrue(s["ok"])
                self.assertIsNone(banned.search(art), banned.search(art) and banned.search(art).group(0))

    def test_no_hardcoded_white_background(self):
        for theme in THEMES:
            _, _, art, _ = run(SAMPLE, "--theme", theme)
            self.assertNotRegex(art, r"background(-color)?:\s*(#fff\b|#ffffff\b|white\b)")

    def test_examples_render_clean(self):
        for f in (ROOT / "examples").glob("*.md"):
            with self.subTest(f=f.name):
                _, s, art, _ = run(f.read_text(encoding="utf-8"))
                self.assertTrue(s["ok"])
                self.assertNotIn("break-all", art)


class Text(unittest.TestCase):
    def test_cjk_latin_spacing(self):
        _, _, art, _ = run(SAMPLE)
        self.assertIn("这是 Claude 的 API", art)

    def test_inline_code_spacing(self):
        _, _, art, _ = run(SAMPLE)
        self.assertRegex(art, r"用 <code[^>]*>npm install</code> 安装")

    def test_punctuation_untouched_by_default(self):
        md = '---\ntitle: t\n---\n\n他说"你好"(真的)。'
        _, _, art, _ = run(md)
        self.assertIn('"你好"(真的)', art)

    def test_punctuation_cjk_opt_in(self):
        md = '---\ntitle: t\npunctuation: cjk\n---\n\n他说"你好"(真的)，见 (API)。'
        _, _, art, _ = run(md)
        self.assertIn("「你好」（真的）", art)
        self.assertIn("(API)", art)

    def test_original_guard_accepts_layout_fences(self):
        orig = "---\ntitle: t\n---\n\n## 节\n\n第一段。\n\n第二段。\n"
        enhanced = "---\ntitle: t\n---\n\n## 节\n\n第一段。\n\n:::aside\n第二段。\n:::\n"
        code, s, _, _ = run(enhanced, original=orig)
        self.assertEqual(code, 0)
        self.assertTrue(s["text_verified_against_original"])

    def test_original_guard_rejects_rewrites(self):
        orig = "---\ntitle: t\n---\n\n第一段。\n"
        code, s, _, _ = run("---\ntitle: t\n---\n\n第一段改过了。\n", original=orig)
        self.assertEqual(code, 2)
        self.assertEqual(s["error"], "text_changed")


class Components(unittest.TestCase):
    def test_code_block_single_line_with_br_and_nbsp(self):
        _, _, art, _ = run(SAMPLE)
        pre = re.search(r"<pre[^>]*>(.*?)</pre>", art, re.S).group(1)
        self.assertNotIn("\n", pre)
        self.assertTrue(pre.startswith("<code"))
        self.assertIn("<br/>&nbsp;&nbsp;&nbsp;&nbsp;", pre)
        self.assertIn("&quot;" if "&quot;" in pre else '"Hi, {name}"', pre)

    def test_footnotes_and_wechat_links(self):
        _, s, art, _ = run(SAMPLE)
        self.assertEqual(s["footnotes"], 1)
        self.assertIn('href="https://mp.weixin.qq.com/s/abc"', art)
        self.assertNotIn('href="https://docs.example.com', art)
        self.assertIn("https://docs.example.com/x", art)  # listed in footnotes

    def test_lavender_signatures(self):
        _, _, art, _ = run(SAMPLE, "--theme", "cosmiclavender")
        self.assertIn("01.</strong>", art)                # numbered section mark
        self.assertRegex(art, r"01\.</strong>.*?>第一节</strong>")  # title kept after the number
        _, _, art2, _ = run("## 一、开始\n\n正文。\n\n## 第二章：继续\n\n正文。", "--theme", "cosmiclavender")
        self.assertIn(">开始</strong>", art2)               # "一、" prefix dropped
        self.assertIn(">继续</strong>", art2)               # "第二章：" prefix dropped
        self.assertIn("EPILOGUE", art)                    # 结语
        self.assertIn("#FAF8FF", art)                     # aside / thesis box
        self.assertIn("border-left:6px solid #7973F7", art)  # quote box

    def test_pine_signatures(self):
        _, _, art, _ = run(SAMPLE, "--theme", "pineink")
        self.assertIn("border-bottom:8px solid #407600", art)
        self.assertGreater(art.count("letter-spacing:0.1em"), 10)

    def test_preview_has_title_and_copy(self):
        _, _, _, prev = run(SAMPLE)
        self.assertIn("<h1>测试文章</h1>", prev)
        self.assertIn("copyContent", prev)


class Checks(unittest.TestCase):
    def test_prepublish_checks(self):
        md = SAMPLE.replace("title: 测试文章", "title: " + "长" * 40)
        _, s, _, _ = run(md)
        items = {c["item"] for c in s["checks"]}
        self.assertIn("title", items)
        self.assertIn("local_images", items)
        self.assertIn("digest", items)


if __name__ == "__main__":
    unittest.main()
