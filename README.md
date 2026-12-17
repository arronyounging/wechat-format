# wechat-format · 公众号排版 Skill

**中文** | [English](README.en.md)

用 Markdown 写作，一条命令排成杂志级的公众号文章。4 套编辑风格主题、36 种排版组件，预览页点一下「复制文章」，粘贴进公众号后台就能发。

| 墨石 | 霓虹黄昏 | 寰宇紫 | 松烟 |
|:---:|:---:|:---:|:---:|
| ![墨石](docs/images/theme-inkstone.png) | ![霓虹黄昏](docs/images/theme-neondusk.png) | ![寰宇紫](docs/images/theme-cosmiclavender.png) | ![松烟](docs/images/theme-pineink.png) |

## 安装

需要 [Claude Code](https://claude.com/claude-code) 和 `python3`（只用标准库，不用装任何依赖）。三种方式任选一种：

```bash
# 方式一：一键安装
curl -fsSL https://raw.githubusercontent.com/arronyounging/wechat-format/main/install.sh | bash

# 方式二：git
git clone https://github.com/arronyounging/wechat-format.git ~/.claude/skills/wechat-format

# 方式三：skills CLI（也支持 Codex、Cursor 等其他 Agent）
npx skills add arronyounging/wechat-format
```

## 使用

在 Claude Code 里：

```
/wechat-format 文章.md
/wechat-format 文章.md --theme cosmiclavender
```

或者直接说「帮我把这篇排成公众号格式」。

1. Claude 读完文章，推荐合适的主题，在需要的地方加上知识盒、引用框等版式
2. 自动打开手机预览页
3. 点「复制文章」，粘贴到 mp.weixin.qq.com 编辑器，完成

不用 Claude 也能单独跑渲染脚本：

```bash
python3 ~/.claude/skills/wechat-format/scripts/render.py 文章.md --theme pineink --open
```

## 为什么用它

- **不改你一个字**：Claude 只加排版标记，渲染前会和原文逐字比对，正文有任何改动就拒绝渲染
- **长文也稳**：1.6 万字的文章 0.15 秒排完，每次结果一样
- **专为公众号适配**：全部内联样式；不用公众号会改坏的列表、表格、引用标签；深色模式下不刺眼；英文单词不会被拆成两半；代码缩进粘贴后不乱
- **外链自动转脚注**：公众号不允许外部链接，正文里的链接自动变成文末「参考链接」，公众号文章链接保留可点
- **发布前检查**：标题超长、缺摘要、本地图片（粘贴后会裂图）、可能防盗链的外部图片，排完就提示

## 主题

| 主题 | 适合 | 气质 |
|------|------|------|
| **墨石**（默认） | 翻译、随笔、设计与手艺类文章 | 暖色、克制，像手工印刷 |
| **霓虹黄昏** | 产品发布、开发者工具、技术公告 | 冷色、利落，Stripe / Linear 风 |
| **寰宇紫** | 深度分析、公司拆解、AI 研究评论 | 大号章节序号、段首句高亮、紫色重点，「认真读」的感觉 |
| **松烟** | 文学性科技随笔、8000 字以上的长文 | 松烟绿章节标题、0.1em 字距，慢读的节奏 |

想要自己的配色：从 `references/themes.md` 复制一份主题 JSON，改颜色，存成 `.json` 文件，用 `--theme 路径/主题.json` 调用。加上 `"base": "cosmiclavender"` 或 `"base": "pineink"`，可以沿用那套主题的特色组件。

## 写法

正常写 Markdown 就行：标题、加粗、列表、表格、代码块、图片、链接都支持。想要特殊版式，用 `:::` 包起来：

```markdown
:::aside
你知道吗——为什么长文需要「休息站」？
每 800–1500 字放一个知识盒，读者的注意力就能被重新拉回来。
:::

:::chapter
Chapter 1
创业生命周期
The startup lifecycle
:::
```

常用的几种：

| 写法 | 效果 |
|------|------|
| `:::aside` | 「你知道吗」知识盒，第一行是标题 |
| `:::highlight` | 居中高亮的核心观点 |
| `:::callout` / `:::warning` / `:::success` | 提示框 |
| `:::steps` | 箭头步骤列表 |
| `:::chapter` | 彩色章节卡片，自动生成目录 |
| `:::manifesto` | 开篇立论块（松烟） |
| `:::reading 延伸阅读` | 公众号文章卡片（寰宇紫） |
| `**整段加粗**` | 寰宇紫下自动变成核心论断框 |
| `==一句话==` | 荧光笔高亮 |

全部 36 种组件见 [`references/components.md`](references/components.md)，完整写法见 [`SKILL.md`](SKILL.md)。

文章开头可以加 frontmatter（都是可选的）：

```yaml
---
title: 文章标题            # 建议不超过 32 字
author: 你的名字           # author + account 会在文末生成作者卡片
account: 公众号名称
theme: inkstone           # inkstone / neondusk / cosmiclavender / pineink
digest: 一句话摘要         # 不超过 128 字
punctuation: keep         # 默认不动标点；写 cjk 会把 "" 换成「」
---
```

## 常见问题

**图片怎么办？** 网络图片粘贴后公众号通常会自动转存；本地图片（如 `./img.png`）粘贴后会裂图，需要在公众号编辑器里重新上传，排版完成时会列出来。

**粘贴后样式丢了？** 请用预览页的「复制文章」按钮复制，不要直接复制 HTML 源码。

**能直接发到草稿箱吗？** 还不能，在计划中。

## 参与

发现排版问题或想要新主题，欢迎提 [Issue](https://github.com/arronyounging/wechat-format/issues)。改组件时请同时更新 `references/components.md` 和 `scripts/render.py`，并运行测试：

```bash
python3 -m unittest discover -s tests
```

## License

MIT
