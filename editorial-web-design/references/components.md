# Components

所有片段都假设已引入 `tokens.md` 的 `:root`。类名可按项目改，规则不变。

## 1. 页面骨架与页头

```css
.wrap { max-width: 1680px; margin: 0 auto; padding: 0 48px; }
.top {
  display: flex; justify-content: space-between; align-items: center;
  padding: 20px 0; border-bottom: 1px solid var(--ink);
  font-size: 14.5px; letter-spacing: .1em; text-transform: uppercase;
  color: var(--muted);
}
.top nav { display: flex; gap: 30px; }
.top a:hover { color: var(--ink); border-bottom: 1px solid var(--rule); }
```

页头只有一条底边，不加背景、不加高度。

## 2. 小号大写标签

```css
.kicker { font-size: 14.5px; letter-spacing: .1em; text-transform: uppercase; color: var(--muted); }
```

用于日期、分类、字段名、表格头。**不要**用到正文或长标题。

## 3. 大标题与导语

```css
.hero h1 {
  font-size: clamp(40px, 8vw, 116px); font-weight: 400;
  line-height: .95; letter-spacing: -.025em;
}
.hero h1 em { font-style: normal; color: var(--accent); }  /* 一处强调 */
.lede { font-size: 23px; line-height: 1.52; margin-top: 34px; }
```

标题 400 字重是关键：不要用 bold 撑气势，用字号和负字距。

## 4. 主栏 + 右侧栏

```css
.front {
  display: grid; grid-template-columns: minmax(0, 1fr) 440px;
  column-gap: 40px; padding-top: 56px;
}
.aside { border-left: 1px solid var(--rule-soft); padding-left: 28px; }
```

侧栏只靠左边一条浅线区分，不加底色、不加卡片。

## 5. 时间轴 / 导轨列表

竖线 + 空心圆点。点的直径 10px、描边 2px；竖线 1px，点中心压在线上。

```css
.rail { list-style: none; border-left: 1px solid var(--rule); margin-left: 4px; }
.rail li { position: relative; padding: 0 0 18px 24px; }
.rail li::before {
  content: ""; position: absolute; left: 0; top: 6px;
  width: 10px; height: 10px; box-sizing: border-box; border-radius: 50%;
  background: var(--paper); border: 2px solid var(--accent);
  transform: translateX(calc(-50% - .5px));
}
.rail li:first-child::before { background: var(--accent); }
.rail .date { font-size: 14.5px; letter-spacing: .1em; text-transform: uppercase; color: var(--muted); }
.rail .title { font-size: 20px; line-height: 1.45; }
.rail .sub { font-size: 18px; font-style: italic; color: var(--muted); }
```

## 6. 分区头

```css
.section { padding: 60px 0 0; }
.section-head { border-bottom: 1px solid var(--ink); padding-bottom: 12px; }
.section-head h2 { font-size: 52px; font-weight: 400; letter-spacing: -.01em; }
```

## 7. 文章行（图 + 文）

```css
.entry {
  display: grid; grid-template-columns: 400px minmax(0, 1fr);
  gap: 44px; padding-bottom: 34px; margin-bottom: 34px;
  border-bottom: 1px solid var(--rule-faint);
}
.entry:last-child { border-bottom: none; margin-bottom: 0; }
.figure {
  width: 100%; aspect-ratio: 400 / 270; border: 1px solid var(--rule-soft);
  border-radius: 5px; display: flex; align-items: center; justify-content: center;
  padding: 14px; background: var(--paper);
}
.entry h3 { font-size: 26px; font-weight: 400; line-height: 1.28; }
.entry p { font-size: 18px; line-height: 1.52; color: var(--muted); margin-top: 10px; }
.entry p b { font-weight: 400; color: var(--ink); }
```

## 8. 胶囊按钮

```css
.pill {
  display: inline-flex; align-items: center; gap: 9px;
  padding: 9px 16px; border-radius: 999px;
  background: var(--accent-deep); color: #fff;
  font-size: 14.5px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase;
  line-height: 1;
}
.pill:hover { filter: brightness(.92); transform: translateY(-1px); }
```

每个页面最多一两个实心胶囊；其余用带下划线的文字链接。

## 9. 表格

```css
.table { width: 100%; border-collapse: collapse; font-size: 16px; }
.table th {
  text-align: left; font-weight: 400; color: var(--muted);
  font-size: 14.5px; letter-spacing: .1em; text-transform: uppercase;
  border-bottom: 1px solid var(--ink); padding: 10px 14px 10px 0;
}
.table td { border-bottom: 1px solid var(--rule-faint); padding: 14px 14px 14px 0; vertical-align: top; }
.table tr:hover td { background: #fafbfa; }  /* 唯一允许的行底色 */
```

不要斑马纹，不要表头色块。

## 10. 表单

```css
.field { display: grid; gap: 7px; font-size: 14.5px; letter-spacing: .1em; color: var(--muted); text-transform: uppercase; }
.input, select, textarea {
  border: 1px solid var(--rule); border-radius: 0; padding: 9px 11px;
  background: var(--paper); color: var(--ink); font: inherit; letter-spacing: 0; text-transform: none;
}
.input:focus { outline: none; border-color: var(--ink); }
```

焦点样式用 `:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }`。

## 11. 书签标签 / 小标签

```css
.badge {
  display: inline-flex; gap: 8px; align-items: center;
  background: var(--accent-deep); color: #fff;
  font-size: 14.5px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase;
  padding: 9px 15px; border-radius: 5px;
  box-shadow: 0 2px 6px rgba(26, 29, 27, .18);  /* 仅此一处允许投影 */
}
.tag {
  display: inline-block; border: 1px solid var(--accent); color: var(--accent-deep);
  font-size: 12.5px; letter-spacing: .1em; text-transform: uppercase;
  padding: 3px 7px; border-radius: 3px;
}
```

## 12. 响应式

```css
@media (max-width: 1060px) {
  h1 { font-size: 78px; }
  .front { grid-template-columns: minmax(0, 1fr) 320px; column-gap: 32px; }
  .entry { grid-template-columns: 320px minmax(0, 1fr); gap: 32px; }
}
@media (max-width: 760px) {
  .wrap { padding: 0 20px; }
  .front { grid-template-columns: minmax(0, 1fr); padding-top: 30px; }
  .aside { border-left: none; border-top: 1px solid var(--rule-soft); padding: 22px 0 30px; }
  .entry { grid-template-columns: minmax(0, 1fr); gap: 16px; }
}
```

两档断点足够；不要为每个组件单独设断点。
