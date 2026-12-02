# Checklists

交付前逐条过。任何一条不过，先改再交付。

## 设计

- [ ] 背景纯白，正文是 `#1A1D1B` 而不是纯黑。
- [ ] 大标题 400 字重、负字距；没有用 bold 撑气势。
- [ ] 小号大写标签只用于元信息，正文和长标题没有大写。
- [ ] 强调色一屏不超过 5 处；正文没有整段变绿。
- [ ] 层级靠 1px 线和留白；没有圆角卡片、没有卡片阴影、没有渐变、没有毛玻璃。
- [ ] 圆角只出现在头像、圆点、图框、胶囊、书签这几处。
- [ ] 阴影只出现在书签/浮起标签（如果用了）。
- [ ] 表头无底色，表格无斑马纹。
- [ ] 主栏 + 侧栏之间是浅线，不是背景块。
- [ ] 时间轴圆点与竖线中心对齐；第一条实心。

## 排版

- [ ] 正文行宽 60–75 字符，行高 1.5–1.6。
- [ ] 中文用的是衬线回退（Songti / Noto Serif CJK / Source Han Serif），不是黑体。
- [ ] 等宽字体只用于引文、日期、编号、代码。
- [ ] 标题与正文的字号差至少 2 倍。
- [ ] 页面左右留白 ≥ 20px；桌面 48px。

## 可访问性

- [ ] 所有可点元素有 `:focus-visible` 描边（灰绿、2px、offset 2px）。
- [ ] 链接不只靠颜色区分：默认带下划线或悬停有下划线。
- [ ] 颜色对比度：正文/背景 ≥ 12:1，小标签 ≥ 5:1。
- [ ] 图片有 `alt`；装饰性 SVG 标 `aria-hidden="true"`。
- [ ] `prefers-reduced-motion: reduce` 时关掉过渡和位移。

## 响应式

- [ ] 1440 / 1024 / 390 三档截图，没有横向滚动条（显式表格容器除外）。
- [ ] 760px 以下两栏变一栏，侧栏的左边线改成上边线。
- [ ] 大标题在手机上不溢出：用 `clamp()` 或换行。
- [ ] 触控目标 ≥ 40px 高。

## 内容卫生

- [ ] 没有占位 Lorem ipsum 残留。
- [ ] 没有把参考站点的文案、图片、字体文件复制进来。
- [ ] 所有外链可点、没有空 `href="#"`。
- [ ] 页面 `<title>` 是两到四个词的名字，不是“XX：一个 XX 页面”。

## 截图命令（Playwright）

```python
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch()
    for width in (1440, 1024, 390):
        page = b.new_page(viewport={"width": width, "height": 1000})
        page.goto("file:///abs/path/demo.html")
        page.screenshot(path=f"/tmp/editorial-{width}.png", full_page=True)
        page.close()
    b.close()
```

看截图时优先检查：线是否连续、留白是否均匀、强调色是否过量、手机端是否溢出。
