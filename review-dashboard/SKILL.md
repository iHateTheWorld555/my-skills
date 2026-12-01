---
name: review-dashboard
description: 一个 JSON/JSONL 文件就能启动的数据评审看板。支持音频波形、图片视频内嵌、字段筛选排序、字段隐藏、项目分组、成组评审（同一 case 的多个训练步数用标签切换并排对比），以及人工标注和字段编辑（直接写回源文件）。当用户说“起看板/做个看板/看下这批数据/人工标注/对比多个模型或多个步数”时使用。
---

# review-dashboard

**只需要一个 JSON 文件**就能起看板：顶层 JSON 数组，或 JSONL（每行一条）。不用写 YAML，不用写前端代码。

## 起服务

```bash
cd <skill 目录>
uv sync                                        # 首次：建 .venv 并装依赖
./quickstart.sh /abs/path/data.json            # 一个文件，默认 8000 端口
./quickstart.sh /abs/path/data.jsonl 8000      # 也支持 JSONL
```

- 看板名取文件名；浏览器打开 `http://<主机IP>:8000`。
- 仓库自带示例：`./start.sh 8000` 会加载 `configs/review-demo.yaml`（成组评审 + 人工标注 + 音频波形）。
- 停服务：`kill -15 $(cat board.pid)`。日志在 `board.log`。
- 端口被占用时换一个；对外访问一般用 80 / 8080 / 8081。

## 数据要求

- UTF-8；每个元素（JSON 数组）或每一行（JSONL）是一个 JSON 对象。
- 音频 / 图片 / 视频字段写路径即可，按后缀自动渲染：
  wav / mp3 / flac / ogg / mp4 / webm / png / jpg / jpeg / gif。
- 绝对路径最稳；相对路径在“一个文件启动”模式下按数据文件所在目录解析。
- 数据文件可以是只读的；只有点“保存”时才需要写权限。

## 看板功能

- 字段筛选（等于 / 包含，可叠加多个条件）、排序、分页；旧 SQL 条件收在「高级筛选」里。
- 音频在列表和详情都能看波形、播放；图片视频内嵌。
- 「显示字段」可隐藏列/字段，刷新后保持（存浏览器 localStorage）。
- 项目分组：配置 `project: <项目名>` 后，顶部看板下拉按项目分组。
- 成组评审：配置 `review_group: {case, variant, system}` 后，同一 case 的多行会聚合成一个样本；
  `variant`（如训练步数）变成标签页，同一标签下各 `system` 并排对比。
- 人工标注：JSON 里以 `human_review-` 开头的字段自动变成标注控件（默认多行文本）。
  单选 / 多选在配置的 `review_fields` 里声明 `type: single|multi` 和 `options`。
- 字段编辑：每个字段旁的「编辑」可改任意 JSON 值，保存后**直接写回源文件对应行**。

写回约束：只改目标行，其余行逐字节保留；同目录临时文件 + 原子替换；并发写加锁；
字段被他人改过会提示冲突；文件不可写时给中文错误。

## 高级：YAML 配置多个看板

把 YAML 放进 `configs/`，`./start.sh 8000` 启动。最小配置：

```yaml
name: my-board
data_files:
  - alias: main
    path: /abs/path/data.jsonl
```

常用可选字段：`project`、`joins`、`media_fields`、`media_roots`、`list_columns`、
`featured_fields`、`default_filter`、`review_fields`、`review_group`。
完整说明见 `README.md`。

## 目录

```
review_dashboard/   后端：FastAPI 路由、DuckDB 数据层、原子写回
templates/          列表 / 详情 / 媒体 / 编辑模板
static/             app.css、app.js、wavesurfer.min.js
tools/              list_fields.py（看字段）、check_join.py（关联键体检）
tests/              pytest
configs/  data/     示例看板和数据
quickstart.sh       一个文件启动
start.sh            YAML 配置模式启动
```

## 验证

```bash
.venv/bin/python -m pytest -q
# 起服务后：200 即通
curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:8000/list?board=<看板名>"
```

## 注意

- 看板无鉴权，只在内网用；媒体路由能读任意路径（历史设计）。
- 写回是整份文件复制后原子替换，文件很大时保存会慢一点。
- `cache/` 是 DuckDB 缓存，源文件变更会自动重建；可随时删。
