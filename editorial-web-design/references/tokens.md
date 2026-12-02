# Tokens

## 颜色

| Token | 值 | 用途 |
|---|---|---|
| `--paper` | `#FFFFFF` | 页面底色 |
| `--ink` | `#1A1D1B` | 正文与主标题（不用纯黑） |
| `--muted` | `#5F6661` | 小号标签、次级说明 |
| `--accent` | `#6F9C7A` | 时间轴圆点、年份、强调字 |
| `--accent-deep` | `#557A5E` | 链接悬停、书签底、主按钮 |
| `--rule` | `#D3DBD5` | 竖线、时间轴导轨、链接下划线 |
| `--rule-soft` | `#E6E9E6` | 栏间分隔、图框 |
| `--rule-faint` | `#DDE2DE` | 区块之间的横向分隔 |

原则：一屏里强调色出现不超过 5 处；颜色不单独承担信息（同时用文字/形状）。

## 字体

```css
--serif: "ET Book", Palatino, "Palatino Linotype", "Songti SC",
  "STSong", "Noto Serif CJK SC", "Source Han Serif SC", Georgia,
  "Times New Roman", serif;
--mono: "Plex Mono", ui-monospace, Menlo, Consolas, "DejaVu Sans Mono",
  "Songti SC", "Noto Serif CJK SC", monospace;
```

- 正文、标题一律 `--serif`；等宽只用于引文、日期、编号、代码。
- 中文必须排在 Latin 衬线之后、`Georgia` 之前，否则会掉到无衬线。
- 不要从参考站点下载字体文件；用系统回退。

## 字号与字重

| 角色 | 桌面 | 平板 ≤1060 | 手机 ≤760 | 字重/字距 |
|---|---|---|---|---|
| 主标题 h1 | 116px | 78px | `clamp(40px,12vw,60px)` | 400 / `-.025em`，`line-height:.95` |

> 116px 且 `white-space: nowrap` 只适合两个词的短名字。标题较长时用
> `clamp(44px, 6.2vw, 88px)` 并允许换行，加 `max-width: 14ch` 控制断行；
> 否则会压到右侧栏。
| 分区标题 | 52px | 42px | 36px | 400 / `-.01em` |
| 子标题 | 33px | 30px | 28px | 400 / `-.01em` |
| 导语 | 23px | 21px | 18.5px | 400 / `line-height:1.52` |
| 正文 | 18–20px | 18px | 17–18px | 400 / `line-height:1.55` |
| 小标签 | 14.5px | 同上 | 同上 | 400 / `.1em`，全大写，`--muted` |
| 引文 | 16px | 同上 | 13px | 等宽斜体 |

## 间距

- 容器：`max-width: 1680px; padding: 0 48px;`；手机 20px。
- 页头：上下 20px，底部 1px 墨线。
- 首屏：上留白 56px；区块之间 34px；大分区之间 60px。
- 行内元素间距：8 / 10 / 14 / 22 / 30px。

## 线

| 线 | 用途 |
|---|---|
| 1px `--ink` | 页头底边、分区标题下边、主分隔 |
| 1px `--rule-soft` | 侧栏左边、图框 |
| 1px `--rule-faint` | 文章/时间轴条目之间的横向分隔 |
| 1px `--rule` | 时间轴竖线、链接下划线 |

线是这套设计的骨架：**先画线，再考虑要不要加背景**。

## 圆角与阴影政策

允许：

- 头像 `border-radius: 50%`，加双环描边（白 + 浅灰）。
- 时间轴圆点 `50%`，2px 灰绿描边、白填充；第一条实心。
- 图片框 `5px`。
- 胶囊按钮 `999px`。
- 书签标签 `5px`，允许一层很轻的投影。

禁止：卡片圆角、卡片阴影、毛玻璃、渐变。

## `:root` 起步

```css
:root {
  --paper: #fff;
  --ink: #1a1d1b;
  --muted: #5f6661;
  --accent: #6f9c7a;
  --accent-deep: #557a5e;
  --rule: #d3dbd5;
  --rule-soft: #e6e9e6;
  --rule-faint: #dde2de;
  --serif: "ET Book", Palatino, "Palatino Linotype", "Songti SC",
    "STSong", "Noto Serif CJK SC", "Source Han Serif SC", Georgia,
    "Times New Roman", serif;
  --mono: "Plex Mono", ui-monospace, Menlo, Consolas, "DejaVu Sans Mono",
    "Songti SC", "Noto Serif CJK SC", monospace;
}
```
