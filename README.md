# yiranpang.github.io

个人主页源码。一个 Python 脚本把 `content/` 里的内容生成为静态网页，只用标准库，没有任何第三方依赖。

## 本地预览

需要 Python 3.11 或更高版本。

```bash
python build.py --serve    # 生成到 dist/ 并在 http://localhost:8000 预览
python build.py            # 只生成
```

推送到 `main` 后，GitHub Actions 会运行 `build.py` 并把 `dist/` 发布到 `gh-pages` 分支。

## 目录

| 路径 | 内容 |
|---|---|
| `content/site.toml` | 个人信息、首页简介、Selected work 卡片、教学、审稿服务 |
| `content/papers.bib` | 论文列表 |
| `content/citations.json` | Google Scholar 引用数 |
| `content/pages/` | 手写的项目页（HTML 片段，自动套用站点页头页脚） |
| `static/` | 原样复制到站点根目录：样式、脚本、字体、图片、CV、论文 PDF |
| `build.py` | 生成器，页面结构也在这里 |
| `update_citations.py` | 从 Google Scholar 抓取每篇论文的引用数 |

## 常见修改

**改简介、链接、教学、审稿列表**：编辑 `content/site.toml`。文本里可以写 `[文字](链接)`、`**加粗**`、`*斜体*`。

**加论文**：在 `content/papers.bib` 里加一条 BibTeX。同一年内按文件中的先后顺序显示。除标准字段外，站点还识别这些字段：

| 字段 | 作用 |
|---|---|
| `abbr={NeurIPS}` | 标题上方的会议或期刊缩写标签 |
| `topic={Federated RL}` | 主题，同时生成论文页顶部的筛选按钮 |
| `highlight={Oral}` | 会议名后的橙色标注 |
| `equal_contrib={2}` | 前 2 位作者标 `*`（共同一作） |
| `pdf={/assets/pdf/papers/xxx.pdf}` | “Paper” 链接直接打开仓库里的 PDF（文件放在 `static/assets/pdf/papers/`） |
| `url` / `doi` | 出版方页面，`url` 优先。有 `pdf` 时显示为 “Publisher”，没有时它就是 “Paper” 链接 |
| `arxiv={2605.27385}` | “arXiv” 链接 |
| `website` / `code` / `dataset` | “Project page” / “Code” / “Dataset” 链接 |
| `google_scholar_id` | 用于显示 “Cited by N”，取自 Scholar 论文页 URL 里 `citation_for_view=` 冒号后的部分 |

这些字段以及 `abstract`、`keywords` 不会出现在页面上可复制的 BibTeX 里。

**加一张 Selected work 卡片**：首页不再分 Projects 和 Selected publications，两者合并为一组带图卡片，同样的卡片也显示在 `/projects/` 顶部。在 `content/site.toml` 里加一段 `[[projects]]`：

```toml
[[projects]]
name = "pFedDB"                     # 短名，可省略，省略时用论文标题作卡片标题
paper = "Pang2026AAAI"              # papers.bib 里的 key：标题、作者、会议标签、链接、引用数都从这条取
summary = "一两句话说明做了什么。"
points = ["关键结果 1", "关键结果 2"]    # 可省略
image = "/assets/img/cards/pfeddb.png"   # 必填，放在 static/assets/img/cards/，宽 1200px 左右
image_alt = "图片的文字描述"
```

- 没有论文的项目不写 `paper`，改写 `tag`、`title`、`url`、`url_label`。
- 选图原则：放能吸引人点进去的图（任务场景、机器人、数据样例），不要放方法框图。
- 图框是 2:1。`image_fit = "cover"` 铺满图框（图片本身做成 2:1 最好）；不写则完整显示在白底上（适合曲线图）。
- 卡片点击后默认去论文的 Project page，没有就打开论文；用 `url` / `url_label` 可以改。
- 卡片数为奇数时，第一张会占满整行，图片按自身比例显示，可以用横幅形状的图。
- `featured = false` 的卡片只出现在 `/projects/`，不上首页。
- 卡片必须有图：缺 `image` 或文件不存在时构建会报错。

**加一个本站内的项目页**：在 `content/pages/` 里新建一个 HTML 片段，再在 `site.toml` 末尾加一段 `[[pages]]`。可以照着 `content/pages/pfeddb.html` 写，里面用到的版式（左栏标题、数字卡片、图、表格、BibTeX 块）都已有样式。

**更新引用数**：

```bash
python update_citations.py             # 刷新所有带 google_scholar_id 的论文
python update_citations.py --missing   # 只抓还没有引用数的论文
```

Google Scholar 经常拦截脚本请求，抓不到的论文会保留原来的数字。`citations.json` 里的 `profile`（总引用、h-index、i10-index）需要手动改。

**换 CV**：覆盖 `static/assets/pdf/Yiran_CV.pdf`，文件名保持不变。

**换头像**：覆盖 `static/assets/img/prof_pic.jpg`。

## 外观

样式都在 `static/style.css`，颜色和字体在文件开头的变量里。配色和字体（Newsreader + Inter）与 GAdapHeadFRL 项目页一致，字体文件放在本仓库里，不依赖外部服务。
