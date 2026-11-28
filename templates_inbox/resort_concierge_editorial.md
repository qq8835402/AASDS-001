# 皮肤规范：resort_concierge_editorial

奢华度假村 / 盛事礼宾导览风。供前端 Agent 仿写**单文件离线 HTML 皮肤**。本稿是视觉与前端合同，不是成品 HTML。

---

## 1. 文档元信息

| 项 | 值 |
|---|---|
| 皮肤 ID | `resort_concierge_editorial` |
| 文件名 | `resort_concierge_editorial.md` |
| 任务 | GIIE-TASK-20261126-C |
| 输入协议 | AASDS-001 标准 JSON（`publication_meta` + `sources[]` + `events[]`） |
| 输出形态 | 单文件 HTML（全部 CSS / JS / SVG 内联） |
| 定位 | 奢华度假村与盛事礼宾导览：把年度/多日行程交给宾客，按时间走、按空间找、按昼夜读 |
| 适用场景 | 度假村/综合体礼宾手册、节庆盛事日程、贵宾欢迎册、博物馆式导览的「日程 + 场所」阅读；手机竖屏为默认阅读面，桌面展开为图文跨页 |
| 非目标 | 不是营销落地页，不是网红卡片墙，不是仪表盘，不是地图应用，不是 `editorial_lookbook` 的换皮 |

### 与 `editorial_lookbook` 的差异

`editorial_lookbook` 是 AASDS-001 既有「文旅数字画册 / 杂志特刊」皮肤：篇章式翻阅、画册出版流程（CLI 渲染、工作台监听、缺图提示词）。本皮肤不复刻该画册版式，也不依赖其 Python 渲染脚本。

本皮肤必须做到而旧画册未作为合同强制的四点：

1. **礼宾时间轴**：用 `season` / `date_range` 做可滚动、可定位的日程轴，而不是仅按篇章堆叠文图。
2. **空间分区卡片**：按 `district` 分组，强调场所气质与到场信息。
3. **昼夜双主题**：`data-theme="day" | "night"`，两套完整 CSS 变量；尊重 `prefers-color-scheme`；手动切换并用 `localStorage` 记忆。夜间是度假村夜景礼宾，禁止简单反色。
4. **沉浸式图文跨页**：封面与盛事详情在桌面为满幅跨页；移动端改为全屏叠层，不模拟桌面跨页。

数据层保持兼容：不得要求扩充 JSON 必填字段；缺字段优雅降级。

---

## 2. 设计原则与交互趋势

原则必须可执行。趋势参考的是博物馆导览与安缦 / 四季 / 威尼斯人一类度假村礼宾界面的共性（时间清楚、场所清楚、光线分昼夜、阅读面克制），不引用未核验的官网或虚构截图。

1. **先时间后空间。** 数据装载完成后，时间轴定位到「今天」所落的 `date_range`；无法解析日期时，定位到第一条有 `date_range` 或 `season` 的事件。禁止让封面挡住日程，进入即可看到轴。
2. **场所是卡片的第一信息，不是装饰标签。** 分区主键是 `district`。卡片第一行是场所名，其次是时段与入场规则。`accent` 只用于 2px 刻度、细线或时间轴节点，不得铺满卡片背景。
3. **昼夜是两套材料，不是反色。** 日间是石灰石纸面与砂金细线；夜间是夜海底、暖窗金与降低后的图片亮度。禁止 `filter: invert()`、禁止把日间色板取反。
4. **跨页是一次只读一条盛事的阅读单元。** 桌面：满幅图文跨页（图 56 / 文 44，或反向，见 §4）。移动端：全屏叠层（`dialog` 或等效），提供关闭与上一条 / 下一条，禁止伪 3D 翻书。
5. **图有等级，空位不充数。** `photo` 与 `ai_visual` 必须从 class 上可区分；凡 `ai_visual` 必须在容器右下角强制水印。无图且非 AI 用中性材质占位，禁止借用其他事件图片或外链图。
6. **信源可追溯，但视觉退后。** 用 `source_ref` 反查 `sources`，以角标或脚注呈现。缺 `source_ref` 或反查失败必须显式标明「信源缺失」，不得静默消失。
7. **动效只服务于定位与开合。** 时间轴滚动、主题切换、跨页/叠层开合使用 280–400ms 缓出。禁止自动轮播、循环视差、弹跳缓动、装饰性光效。
8. **离线即完整礼宾手册。** 打开文件或本地预览即可阅读。禁止海外 CDN、禁止外链字体与 icon font、禁止 Google Maps 或其他在线地图 SDK。空间分区是卡片分组，不是地图。

---

## 3. 视觉规范

### 3.1 色板（CSS 变量，必须完整两套）

日间：暖石灰石、墨褐正文、细金、砂石、浅海青灰。夜间：夜海深底、象牙正文、暖窗金、低饱和海青。事件 `accent` 写入元素的 `--event-accent`，仅作细强调；非法或不存在时回退 `--accent-fallback`。

```css
:root,
[data-theme="day"] {
  --bg: #f3eee6;
  --bg-elev: #fbf7f1;
  --bg-mute: #e7dfd2;
  --ink: #2b261f;
  --ink-muted: #6a6157;
  --ink-faint: #8a8176;
  --line: rgba(91, 70, 42, 0.18);
  --line-strong: rgba(91, 70, 42, 0.36);
  --gold: #a6844a;
  --gold-soft: #c4a574;
  --sand: #d9cbb6;
  --sea: #3e5a63;
  --sea-mist: #8aa0a6;
  --accent-fallback: #a6844a;
  --overlay: rgba(22, 18, 14, 0.46);
  --focus: #8a6a32;
  --badge-ai-bg: rgba(22, 18, 14, 0.62);
  --badge-ai-fg: #f6f0e6;
  --badge-ai-border: rgba(246, 240, 230, 0.35);
  --img-filter: none;
  --shadow-overlay: 0 24px 64px rgba(43, 38, 31, 0.18);
}

[data-theme="night"] {
  --bg: #0e1518;
  --bg-elev: #172024;
  --bg-mute: #121a1e;
  --ink: #e8e0d4;
  --ink-muted: #a89f93;
  --ink-faint: #7d766c;
  --line: rgba(201, 166, 107, 0.22);
  --line-strong: rgba(201, 166, 107, 0.42);
  --gold: #c9a66b;
  --gold-soft: #e0c58a;
  --sand: #3a342c;
  --sea: #1a3a44;
  --sea-mist: #4e7a86;
  --accent-fallback: #c9a66b;
  --overlay: rgba(6, 10, 12, 0.72);
  --focus: #e0c58a;
  --badge-ai-bg: rgba(10, 12, 14, 0.72);
  --badge-ai-fg: #f3ece0;
  --badge-ai-border: rgba(243, 236, 224, 0.38);
  --img-filter: brightness(0.86) saturate(0.92);
  --shadow-overlay: 0 28px 72px rgba(0, 0, 0, 0.48);
}

html, body {
  background: var(--bg);
  color: var(--ink);
}
```

夜间附加规则（必须遵守）：

- 图片容器可使用 `filter: var(--img-filter)`，只作用于 `img`，**不得**作用于水印。
- 跨页/叠层用 `--bg-elev` 与暖金细线，保留层次；不要改成纯黑白。
- 焦点环使用 `--focus`，夜间仍清晰可见。

### 3.2 字体栈（仅系统字体，禁止外链）

```css
:root {
  --font-sans: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei",
    "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
    "WenQuanYi Micro Hei", sans-serif;
  --font-serif: "Songti SC", "STSong", "Noto Serif CJK SC", "Noto Serif SC",
    "Source Han Serif SC", "SimSun", "Times New Roman", serif;
  --font-mono: ui-monospace, "SF Mono", "Cascadia Mono", "Sarasa Mono SC",
    "Noto Sans Mono", "Microsoft YaHei", Consolas, monospace;
}

body { font-family: var(--font-sans); }
.display, .event-title, .cover-title { font-family: var(--font-serif); }
.event-id, .source-id, time, .tabular { font-family: var(--font-mono); }
```

禁止 `@import`、禁止 `<link>` 加载 Google Fonts / fonts.gstatic 或其他字体 CSS。本机已装 Noto 时可作为回退，未装则自然走到下一候选，不得远程拉取。

### 3.3 字号层级

| 角色 | class 建议 | 规格 |
|---|---|---|
| 封面主标题 | `.cover-title` / `.display` | 40–56px（手机 32–40px），字重 500–600，行高 1.2，字距 0.02em |
| 盛事标题 | `.event-title` | 28–32px（手机 22–26px），行高 1.3 |
| 分区 / 季节名 | `.section-kicker` | 13px，字距 0.12em，字重 500，可全角或保持原文，不大写英文强制变换中文 |
| 英文副题 | `.title-en` | 14–16px，字重 400，`--ink-muted` |
| 正文 / 亮点 | `.highlight` / `.body` | 15–16px，行高 1.65 |
| 元信息（时段、入场、场所） | `.meta` | 13px，行高 1.45 |
| 角标 / 水印 / 脚注 | `.badge` / `.ai-visual-badge` / `.footnote` | 11px，字距 0.04–0.08em，行高 1.2 |

标题用衬线，界面与正文用无衬线。不要用超细字重（< 400）作为夜间正文。

### 3.4 间距 / 网格

- 间距刻度：4 / 8 / 12 / 16 / 24 / 32 / 48 / 64 / 96px。
- 桌面版心最大宽度 1280px，左右页边不少于 48px；宽屏两侧留白，不要拉满 100%。
- 手机页边 20px，底栏（主题切换 / 关闭）预留 64px 安全区，并计入 `env(safe-area-inset-*)`。
- 时间轴轨道高度 96–120px（手机 80–96px），与下方内容用 32–48px 隔开。
- 分区卡片网格：桌面 2 列（宽屏可 3 列），列间距 24px；手机 1 列。
- 跨页：桌面左右分栏，中间 1px `--line`；不要卡片式圆角包围整个跨页。

### 3.5 圆角、阴影、材质

- 默认圆角 **0–2px**。芯片 / 主题开关最多 `2px`。媒体框、跨页、分区卡均为直角或 2px，禁止 12px+ 网红圆角。
- 页面主流程不用投影。仅全屏叠层与夜间下拉使用 `--shadow-overlay`。
- 分隔用 1px `--line` 细线，关键分割可用 `--gold` 的 1px 线，长度不超过 48px 的短金线可作为章节息标。
- 中性占位背景：日间 `--bg-mute` 加极淡砂地质感（CSS 渐变即可，禁止外链纹图）；夜间 `--bg-mute`。

### 3.6 动效时长

```css
:root {
  --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
  --duration-theme: 320ms;
  --duration-panel: 360ms;
  --duration-move: 280ms;
}
```

- 主题切换：320ms 过渡 `background`、`color`、`border-color`。不要闪白。
- 跨页 / 叠层开合：360ms 透明度 + 轻微位移（不超过 16px）。`prefers-reduced-motion: reduce` 时时长改为 0.01ms，仅切换可见性。
- 时间轴定位：`scroll-behavior: smooth`，但减少动效时关闭。
- 禁止无限动画、骨架屏闪烁超过一次、悬停放大超过 1.02。

---

## 4. 信息架构与页面 / 模块结构

根结构建议（骨架，不是成品页）：

```html
<html lang="zh-Hans" data-theme="day">
<body class="skin-resort-concierge">
  <a class="skip-link" href="#timeline">跳到日程</a>
  <header class="masthead"></header>
  <section class="cover-spread" id="cover"></section>
  <nav class="timeline" id="timeline" aria-label="礼宾日程时间轴"></nav>
  <main>
    <section class="district-board" id="districts" aria-label="空间分区"></section>
    <section class="event-index sr-only-heading" aria-label="全部盛事"></section>
  </main>
  <dialog class="event-spread" id="event-spread"></dialog>
  <footer class="colophon"></footer>
  <script type="application/json" id="aasds-data">{/* AASDS-001 JSON */}</script>
</body>
</html>
```

### 4.1 页眉 `.masthead`

展示 `publication_meta.brand_code`（无则省略）、`title`、`subtitle`、`edition`。右侧：昼夜切换按钮。`publication_id` 可作为不抢眼的编号，用等宽小字。

### 4.2 封面跨页 `.cover-spread`

- 有 `cover_image`：满幅媒体框，按 §5.2 / §6 判定 `photo` 或 `ai_visual`（封面默认按实拍处理，除非数据另行标注；本协议封面仅有文件名、无 `media_status` 时视为 `photo`）。
- 无封面图：纯排版封面（衬线标题 + 短金线 + 副标题），不要伪造图片。
- 桌面可作首屏跨页；提供「查看日程」锚点，滚向 `#timeline`。不要自动全屏锁死。

### 4.3 礼宾时间轴 `.timeline`

- 以 `season` 为主刻度分组；同一 `season` 下按 `date_range` 原文顺序排列（不要擅自解析失败后重排整表；解析成功可用于「定位到今天」，但显示文本必须用原文 `date_range`）。
- 每个节点至少显示：`season`（组头）、`date_range`、`title`（可截断一行）、`event_id`。
- 横向可滚动，`scroll-snap-type: x mandatory`；当前节点用 `--event-accent` 或 `--gold` 作 2px 指示点。
- 点击节点：滚动到对应分区卡片，并允许打开该盛事跨页 / 叠层。
- 提供「定位到今天」按钮；无法解析任何日期时隐藏该按钮，不报错。

### 4.4 空间分区 `.district-board`

- 按 `district` 分组。空值或「原文未标注」归入组名 **「空间未标注」**，不得编造街区名。
- 每组：组头为场所名 + 事件计数；组内是该区事件卡。
- 卡片内容见 §5.3。一组一张「空间气质」并不另要插画；用排版、留白与一张首图（若有）即可。

### 4.5 盛事跨页 / 叠层 `.event-spread`

桌面（≥1024px）：满幅图文跨页。推荐左图右文；若无图，则左为中性占位或纯文字跨页，不要留破碎的空栏。

移动端（<1024px）：`<dialog>` 全屏叠层，图在上、文在下，底栏提供关闭、上一条、下一条。不要左右翻页手势作为唯一关闭手段。

关闭后焦点回到触发该条的卡片或时间轴节点。

### 4.6 页脚 `.colophon`

信源一览（`sources[]` 的 `name`，有 `url` 则以纯文本 + 可点击的本地可读链接展示，不嵌入第三方预览）。注明本页为离线导览。不写假版权年或未提供的机构名。

---

## 5. 组件清单与 class 合同

允许增加纯展示用 class / `data-*`，不得因此要求 JSON 新增必填项。下列名称是合同，实施时保持字面一致。

### 5.1 主题与根节点

| 名称 | 约定 |
|---|---|
| `html[data-theme="day"]` / `html[data-theme="night"]` | 唯一主题开关。页面加载时写入，切换时更新。 |
| `.skin-resort-concierge` | body 皮肤根 class |
| `.theme-toggle` | 手动切换按钮，`aria-pressed` 在 night 时为 true |
| `data-event-id` | 事件节点 / 卡片 / 跨页上的事件 id |
| `--event-accent` | 行内 CSS 变量，来自 `accent` |

### 5.2 媒体框、`photo` / `ai_visual`、水印（强制）

**推荐 HTML 结构（可直接粘贴）：**

```html
<figure class="media-frame photo">
  <img src="01_路环荔枝碗船厂冬日市集.jpg" alt="路环荔枝碗船厂冬日市集">
</figure>

<figure class="media-frame ai_visual">
  <img src="optional-local-or-data-uri.jpg" alt="teamLab 超自然空间 澳门常设展">
  <span class="ai-visual-badge">AI 视觉概念图 · 仅供参考</span>
</figure>

<figure class="media-frame ai_visual is-pending">
  <div class="media-placeholder" role="img" aria-label="AI 视觉概念图待补"></div>
  <span class="ai-visual-badge">AI 视觉概念图 · 仅供参考</span>
</figure>

<figure class="media-frame media-none">
  <div class="media-placeholder" role="img" aria-label="暂无配图"></div>
</figure>
```

规则：

- 实拍：容器 class 必须包含 `photo`，**不得**加水印。
- AI 概念图（含尚无 `image` 的待补）：容器 class 必须包含 `ai_visual`，**必须**在右下角渲染水印，文案一字不差：`AI 视觉概念图 · 仅供参考`。
- 无图且非 AI：`media-none` + 中性占位，**不加**该水印。
- 水印是容器的子元素，不得写进 `img` 的替换内容里；`img` 不得盖住水印。

**可直接粘贴的 CSS：**

```css
.media-frame {
  position: relative;
  display: block;
  margin: 0;
  overflow: hidden;
  isolation: isolate;
  background: var(--bg-mute);
}

.media-frame > img {
  position: relative;
  z-index: 0;
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  filter: var(--img-filter);
}

.media-placeholder {
  min-height: 220px;
  width: 100%;
  height: 100%;
  background:
    linear-gradient(180deg, transparent 0%, rgba(0, 0, 0, 0.04) 100%),
    var(--bg-mute);
}

.ai-visual-badge {
  position: absolute;
  right: 10px;
  bottom: 10px;
  z-index: 5;
  pointer-events: none;
  user-select: none;
  white-space: nowrap;
  padding: 4px 8px;
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: 0.04em;
  color: var(--badge-ai-fg);
  background: var(--badge-ai-bg);
  border: 1px solid var(--badge-ai-border);
  border-radius: 0;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.25);
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}

@media print {
  .ai-visual-badge {
    background: #1a1612 !important;
    color: #f6f0e6 !important;
    border-color: #f6f0e6 !important;
    opacity: 0.92;
  }
}
```

对比度与可见性要求：文字与徽标底的对比须达到可读（浅色字 + 深色半透明底，不小于约 0.6 不透明度）。截图、打印仍须可见（`print-color-adjust: exact`）。夜间主题不得把徽标做成融入背景的同色。水印不得被 `overflow` 裁切；若图框过窄，允许徽标缩到 10px，但文案不得改写、不得省略。

### 5.3 空间分区卡片 `.district-card`

```html
<article class="district-card" data-event-id="EVT-01" style="--event-accent: #a6844a">
  <figure class="media-frame photo">...</figure>
  <p class="section-kicker">路环荔枝碗船厂片区</p>
  <h3 class="event-title">路环荔枝碗船厂冬日市集</h3>
  <p class="title-en" hidden></p>
  <p class="meta"><time>2026年12月5日-12月20日</time> · 免费入场</p>
  <p class="highlight">老船厂改造的手作市集，逢周末加开夜场，设本地渔家菜体验摊位。</p>
  <button class="source-badge" data-source-id="SRC-杂乱稿件澳门冬季文旅-0004-02" type="button">…</button>
</article>
```

空的 `title_en`、空的 `highlight` 不渲染（或 `hidden`）。不要留「暂无亮点」之类编造句。

### 5.4 时间轴节点 `.timeline-item`

```html
<div class="timeline-group" data-season="春季 · 新春贺岁">
  <p class="section-kicker">春季 · 新春贺岁</p>
  <ol class="timeline-track">
    <li class="timeline-item" data-event-id="MC26-01" style="--event-accent: #f59e0b">
      <button type="button">
        <span class="meta">2026-02-17 至 2026-02-28</span>
        <span class="event-title">2026「欢乐春节」贺岁盛事暨无人机烟花汇演</span>
      </button>
    </li>
  </ol>
</div>
```

### 5.5 信源角标 `.source-badge`

有匹配信源：展示 `source_id` 或 `name`（默认 `name`，等宽补充 `source_id`）。可展开 `quote` / `url` / `locator` / `kind`（仅展示已有字段）。无 `source_ref` 或无法在 `sources` 中匹配：角标文案为 **「信源缺失」**，不可点击展开虚构来源。图标用内联 SVG，禁止 icon font。

### 5.6 主题开关 `.theme-toggle`

按钮文案用「日间 / 夜间」，不要只用太阳月亮图标而无文字。图标若使用，必须是内联 SVG。

---

## 6. AASDS-001 JSON 字段映射与缺省规则

### 6.1 数据装载（强制）

优先：

```html
<script type="application/json" id="aasds-data">
  {/* 完整 AASDS-001 JSON */}
</script>
```

备选：由皮肤脚本读取**同目录相对路径**的本地 JSON（如 `./publication_data.json`）。禁止 `fetch` 海外 API，禁止把数据放到第三方存储。`file://` 下相对路径读取可能被浏览器拦截，故交付默认必须内嵌 `#aasds-data`。解析失败时在页眉下显示「数据无法读取」，不要白屏，不要用示例假数据顶替。

### 6.2 空值与「原文未标注」

下列情况一律按**空值**处理，不得当作真实文案渲染，不得据此虚构内容：

- 字段缺失、`null`、`undefined`
- 空字符串 `""`，或仅空白
- 字面量 `原文未标注`

空值在本皮肤中的界面策略：**不渲染该信息行**（标题除外）。`title` 缺失时降级显示 `event_id`，再缺失则显示「未命名盛事」。`district` 空值归入「空间未标注」。

### 6.3 字段 → 界面对照表

**`publication_meta`**

| 字段 | 必填 | 映射到 | 缺省 |
|---|---|---|---|
| `publication_id` | 是 | 页眉等宽编号、`document` 元信息 | 不显示编号 |
| `title` | 是 | 页眉与封面主标题、`<title>` | 「未命名出版物」 |
| `subtitle` | 否 | 页眉 / 封面副题 | 不渲染 |
| `brand_code` | 否 | 页眉品牌码 | 不渲染 |
| `edition` | 否 | 页眉或页脚版本行 | 不渲染 |
| `cover_image` | 否 | 封面媒体框 `img` 的相对路径或脚本注入源 | 纯排版封面 |

**`sources[]`**

| 字段 | 必填 | 映射到 | 缺省 |
|---|---|---|---|
| `source_id` | 是 | 反查键、角标等宽 id | 该条信源不可用 |
| `name` | 是 | 角标主文案、页脚信源名 | 回退 `source_id` |
| `url` | 否 | 展开层中的链接 | 不渲染链接 |
| `kind` | 否 | 展开层次要信息 | 不渲染 |
| `locator` | 否 | 展开层（如稿件行号） | 不渲染 |
| `quote` | 否 | 展开层摘录 | 不渲染 |

**`events[]`**

| 字段 | 必填 | 映射到 | 缺省 |
|---|---|---|---|
| `event_id` | 是 | `data-event-id`、时间轴与跨页编号 | 跳过该条并在控制台/页脚记缺项，不崩 |
| `title` | 是 | 卡片 / 轴 / 跨页标题 | 见 §6.2 |
| `title_en` | 否 | `.title-en` | 空则不渲染 |
| `date_range` | 否 | 时间轴主文本、卡片 `time`、跨页时段 | 不渲染时段；不影响入轴（可仅靠 season） |
| `district` | 否 | 空间分组键、组头、卡片 kicker | 「空间未标注」 |
| `category` | 否 | 跨页次要元信息 | 不渲染 |
| `admission` | 否 | 卡片 / 跨页入场规则 | 不渲染 |
| `highlight` | 否 | 卡片摘要与跨页正文 | 不渲染 |
| `season` | 否 | 时间轴组头 | 归入「季节未标注」 |
| `accent` | 否 | `--event-accent`（须为可解析色值，如 `#f59e0b`） | `--accent-fallback` |
| `source_ref` | 否 | 用其值匹配 `sources[].source_id` | 「信源缺失」 |
| `image` | 否 | 媒体框相对文件名 / 注入源 | 见 §6.4 |
| `media_status` | 否 | `real_photo` \| `ai_visual_pending` \| `none`，驱动媒体 class | 见 §6.4 |
| `ai_visual` | 否 | 布尔，驱动媒体 class | 见 §6.4 |
| `ai_visual_label` | 否 | 不直接替代水印文案；可作内部状态或辅助标注（`REAL_PHOTO_LOCKED` / `AI_VISUAL_PENDING`） | 忽略 |

不得另立必填字段。不得要求 `accent`、`title_en`、`image` 等必须存在。可用可选 `data-season`、`data-district`、`data-media` 等纯展示属性。

### 6.4 媒体 class 映射规则（强制）

按以下顺序判定，每个事件只落在一种状态：

1. 若 `ai_visual === true` **或** `media_status === "ai_visual_pending"` → class `ai_visual`，**必须**加水印。有 `image` 则渲染 `img`；无 `image` 也要占位容器 + 同样水印（加 `is-pending`）。
2. 否则，若存在非空 `image`，且（`ai_visual === false` **或** `media_status === "real_photo"` **或** 二者皆未提供）→ class `photo`，不加水印。
3. 否则（无图且非 AI，或 `media_status === "none"`）→ class `media-none`，中性占位，不加水印。

冲突时以规则 1 优先：例如 `ai_visual === true` 同时标了 `real_photo`，仍按 AI 处理并加水印。`source_ref` 无法匹配时不影响媒体判定。

`image` 只允许相对路径、data URI，或运行时由皮肤脚本注入的本地 / 内联资源。禁止把文件名拼成海外 CDN URL。

### 6.5 用 `source_ref` 反查信源

```js
function lookupSource(data, event) {
  const ref = event && event.source_ref;
  if (!ref || !String(ref).trim()) return null;
  const list = Array.isArray(data.sources) ? data.sources : [];
  return list.find((s) => s.source_id === ref) || null;
}
```

匹配成功：角标展示 `name`（辅以 `source_id`），展开已有的 `quote` / `url` / `locator` / `kind`。匹配失败或无 `source_ref`：展示「信源缺失」。不要因为信源没有 `url` 而隐藏角标。

---

## 7. 强制技术约束

本章为硬性验收，违反即不合格。

### 7.1 单文件内联，严禁海外 CDN

- 全部 CSS、JS、SVG 图标必须写在这一份 HTML 内（`<style>`、`<script>`、内联 SVG）。
- **严禁**引用任何海外 CDN，包括但不限于：Google Fonts、fonts.gstatic、cdnjs、jsDelivr、unpkg、esm.sh、Google Maps JS，以及任何 `fonts.googleapis.com` / `cdn.jsdelivr.net` / `unpkg.com` / `maps.googleapis.com`。
- 字体只用 §3.2 系统字体栈。禁止外链 icon font。图标只用内联 SVG 或纯 CSS。
- 图片只允许相对路径、data URI、或运行时由皮肤脚本注入的本地 / 内联资源。
- 允许的网络行为：无。打开即离线可用。同目录相对 JSON 仅为开发备选，交付件以 `#aasds-data` 内嵌为准。

### 7.2 图片双样式与水印

必须实现 `photo` 与 `ai_visual` 两个样式类，映射规则见 §6.4。凡 `ai_visual`，右下角强制渲染半透明水印，文案一字不差：

`AI 视觉概念图 · 仅供参考`

结构与 CSS 以 §5.2 为准（定位在容器右下角、半透明、`z-index` 高于图片、不可被图覆盖、对比度足够、打印与截图可见）。不得用 JS 在画布上把水印烤进位图作为唯一实现——DOM 徽标必须存在，便于验收与打印。

### 7.3 输入接口兼容 AASDS-001

皮肤必须直接消费 §6 所列标准 JSON，不得另立必填字段。缺字段、空字符串、「原文未标注」按 §6.2 降级，脚本不得抛出未捕获错误导致白屏。示例自测文件：`macao_2026_events.json`（无图、无 `media_status` / `ai_visual`、有 `accent` 与信源 `url`）与 `publication_data.json`（含实拍、AI 待补、空 `title_en`、「原文未标注」、信源 `kind` / `locator` / `quote`、无 `url`）。两份都须可运行。

---

## 8. 交互说明

### 8.1 昼夜主题

- 属性：`document.documentElement.dataset.theme = "day" | "night"`。
- 记忆键（固定）：`localStorage["aasds.resort_concierge_editorial.theme"] = "day" | "night"`。
- 初始化：若有合法记忆值则用之；否则 `matchMedia("(prefers-color-scheme: dark)")` 为 night，否则 day。
- 仅在**没有**用户记忆时，监听 `prefers-color-scheme` 变化并跟随。用户手动切换后写入 localStorage，不再跟随系统，直到清除该键。
- `localStorage` 不可用时（隐私模式等）忽略记忆，不抛错。
- 切换按钮必须可用键盘操作，并更新 `aria-pressed`。

### 8.2 时间轴

- 横向溢出滚动，触控滑动，桌面可点左右小按钮（内联 SVG）或 Shift+滚轮（若实现滚轮映射，须避免与页面竖向滚动冲突）。
- 点击节点：将对应 `.district-card` 滚入视野并 `:focus`，再次激活或点「展开」打开跨页 / 叠层。
- 「定位到今天」：把今天落在已解析出的闭区间内的第一条事件设为当前；解析不了则不移动。

### 8.3 详情打开 / 关闭

- 打开：点击卡片主区域、时间轴「展开」、或键盘 Enter / Space（焦点在卡片上）。
- 关闭：关闭按钮、`Escape`、桌面可点跨页以外的遮罩（若有遮罩）。移动端全屏叠层必须有明确关闭按钮，不能只靠下滑。
- 上一条 / 下一条在当前过滤或完整列表的顺序中移动（本皮肤默认无筛选条；若实现季节点选，则在当前可见集内移动）。
- 打开时锁定背景滚动；关闭后恢复滚动位置与焦点。

### 8.4 键盘与触控

- 焦点可见：`:focus-visible` 使用 `--focus` 2px 环，不要 `outline: none` 而不给替代。
- Tab 顺序：跳过链接 → 页眉 / 主题开关 → 时间轴 → 分区卡片 → 页脚。叠层打开时焦点陷阱在叠层内。
- 触控目标不小于 44×44px（时间轴节点、开关、关闭、信源角标）。
- 不依赖悬停才能看到入场规则或水印。

### 8.5 筛选（可选、轻量）

本皮肤主交互不是情报式多过滤器。若做，只允许按 `season` 或 `district` 点选组头过滤，纯前端、无联网。清空后回到全表。不做依赖后端的搜索。

### 8.6 离线

无 Service Worker 要求。不发起外网请求即视为离线合格。相对图片在文件与图片同目录（或指定 media 目录以相对路径引用）时可见；缺图走占位，不出现破碎的外链图标。

---

## 9. 响应式断点

手机竖屏礼宾优先，桌面再展开跨页与多列分区。

| 断点 | 范围 | 布局 |
|---|---|---|
| 手机竖屏 | `< 768px` | 单栏；时间轴横向滑；分区一列；详情为全屏叠层；封面为满幅竖向图文，不是左右跨页 |
| 平板 | `768px–1023px` | 分区可 2 列；详情仍用全屏叠层（避免半生不熟的左右跨页） |
| 桌面 | `≥ 1024px` | 版心居中；分区 2–3 列；封面与盛事详情为满幅图文跨页 |
| 宽屏 | `≥ 1440px` | 版心仍不超过 1280px，两侧加大留白，不要把跨页拉得过宽导致一行正文过长（正文栏最大约 36em） |

横屏手机：时间轴仍横向；详情叠层允许图文左右压缩，但保持单屏可关。尊重 `safe-area-inset-bottom`。

打印：浅色纸面（可强制日间色或单独 `@media print` 浅底深字），保留水印与信源，隐藏主题开关与纯装饰。

---

## 10. 前端 Agent 实施步骤

1. 建单文件 HTML：根节点 `lang="zh-Hans"`，`data-theme` 先不写死夜色；内联 `<style>` 写入 §3 变量与 §5.2 媒体 CSS。
2. 将 AASDS-001 JSON 写入 `<script type="application/json" id="aasds-data">`。用 `JSON.parse` 读取，做 §6.2 空值规范化。
3. 渲染页眉 / 封面 / 时间轴 / 分区卡片 / 页脚。每条事件按 §6.4 生成 `photo` | `ai_visual` | `media-none`。图标全部改成内联 SVG。
4. 实现主题初始化、手动切换、`localStorage` 记忆与 `prefers-color-scheme` 回退（§8.1）。
5. 实现时间轴滚动、今天定位、卡片聚焦；桌面跨页与移动端 `<dialog>` 叠层；焦点陷阱与 `Escape`。
6. 实现 `source_ref` 反查与「信源缺失」。核对页面源码中无 CDN、无外链字体。
7. 用 `publication_data.json` 与 `macao_2026_events.json` 各跑一遍 §11。不提交独立 CSS/JS 文件，不产出多页站点。

---

## 11. 验收清单

可用仓库示例 JSON 自测。勾选前须在无外网或断网条件下打开该单文件。

**强制约束**

- [ ] 单一 HTML 文件；CSS / JS / SVG 全部内联，无外部样式表或脚本文件依赖
- [ ] 源码中不出现 Google Fonts、fonts.gstatic、cdnjs、jsDelivr、unpkg、esm.sh、Google Maps JS 或其他海外 CDN
- [ ] 字体仅为系统栈（含 PingFang SC / Hiragino Sans GB / Microsoft YaHei / Songti SC / 本地 Noto 回退）
- [ ] 图标为内联 SVG 或 CSS，无外链 icon font
- [ ] 图片仅为相对路径、data URI 或脚本注入的本地 / 内联资源
- [ ] 实现 class `photo` 与 `ai_visual`
- [ ] 凡 `ai_visual`（含无图待补）在容器右下角显示水印，文案一字不差为 `AI 视觉概念图 · 仅供参考`
- [ ] 水印半透明、未被图片覆盖、日夜间对比可读，打印 / 截图仍可见
- [ ] `photo` 与 `media-none` 不出现该水印
- [ ] 直接消费 AASDS-001：`publication_meta`、`sources[]`、`events[]`，无额外必填字段
- [ ] 数据来自 `#aasds-data` 或同目录相对路径，无海外 API

**字段映射（两份示例都要过）**

- [ ] `publication_data.json`：封面使用 `cover_image`；EVT-01 / EVT-03 为 `photo` 且无水印；EVT-02 / EVT-04 为 `ai_visual` 占位 + 水印（无 `image` 也不缺徽标）
- [ ] `publication_data.json`：空 `title_en` 不显示空行；`category` / `admission` / `highlight` / `district` 为「原文未标注」时按空值处理（不把这四个字当作正文，district 进「空间未标注」）
- [ ] `publication_data.json`：四条 `source_ref` 均可反查；展开可见 `quote` / `locator` / `kind`；无 `url` 时不渲染链接、不报错
- [ ] `macao_2026_events.json`：六条事件均无图且无 AI 标记 → 全部中性占位、无 AI 水印
- [ ] `macao_2026_events.json`：`accent` 作用在细强调；`title_en`、`season`、`date_range` 进入时间轴与卡片；信源 `url` 可在展开层打开
- [ ] 缺 `event_id` / `title` / `source_ref` 的手工改包测试：不白屏；缺信源显示「信源缺失」

**本皮肤交互与视觉**

- [ ] 时间轴可横向滚动、可点选定位到对应卡片；有可解析日期时「定位到今天」可用
- [ ] 事件按 `district` 分组为空间卡片
- [ ] `data-theme` 为 `day` 或 `night`，两套变量均生效，夜间非反色
- [ ] 系统深色模式在无记忆时生效；手动切换后写入 `localStorage` 并在刷新后保持
- [ ] 桌面打开详情为满幅图文跨页；宽度 `< 1024px` 为全屏叠层
- [ ] `Escape` 关闭详情；焦点返回触发点；`prefers-reduced-motion` 时无位移动画
- [ ] 版式克制：大留白、细金 / 砂石 / 夜海色、直角或 2px 圆角，无网红大圆角卡片墙
- [ ] 断网打开仍可完整阅读（缺本地图时走占位，不出现 CDN 失败）

---

## 附录 A. 主题初始化参考（片段，非整页）

```js
const THEME_KEY = "aasds.resort_concierge_editorial.theme";

function systemTheme() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "night" : "day";
}

function applyTheme(theme, persist) {
  const next = theme === "night" ? "night" : "day";
  document.documentElement.setAttribute("data-theme", next);
  const btn = document.querySelector(".theme-toggle");
  if (btn) btn.setAttribute("aria-pressed", String(next === "night"));
  if (persist) {
    try { localStorage.setItem(THEME_KEY, next); } catch (e) {}
  }
}

function initTheme() {
  let stored = null;
  try { stored = localStorage.getItem(THEME_KEY); } catch (e) {}
  const initial = stored === "day" || stored === "night" ? stored : systemTheme();
  applyTheme(initial, false);
  const mq = window.matchMedia("(prefers-color-scheme: dark)");
  const onSys = () => {
    let now = null;
    try { now = localStorage.getItem(THEME_KEY); } catch (e) {}
    if (now !== "day" && now !== "night") applyTheme(systemTheme(), false);
  };
  if (mq.addEventListener) mq.addEventListener("change", onSys);
  else if (mq.addListener) mq.addListener(onSys);
}
```

