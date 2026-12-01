"""Routes for the server-rendered dashboard and its inline controls."""

from __future__ import annotations

import json
import threading
import urllib.parse
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .config import BoardConfig, DEFAULT_LIST_COLUMN_COUNT
from .data import DEFAULT_PAGE_SIZE, BoardData, DataError, Field, FieldFilter, TempJoin
from .edit import EditConflict, EditError, FieldEdit, field_at, json_text, write_field
from .media import resolve_path
from .render import build_tree, cell_text, collect_media, declared_media, parse_raw, path_value, pretty

MAX_PAGE_SIZE = 500
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


class BoardRegistry:
    def __init__(self, boards: list[BoardConfig], cache_dir: str | Path):
        self.boards = boards
        self.cache_dir = Path(cache_dir)
        self.boards_by_name = {board.name: board for board in boards}
        self.projects: dict[str, list[str]] = {}
        self.ungrouped: list[str] = []
        for board in boards:
            if board.project:
                self.projects.setdefault(board.project, []).append(board.name)
            else:
                self.ungrouped.append(board.name)
        self.loaded: dict[str, BoardData] = {}
        self.lock = threading.Lock()

    @property
    def names(self) -> list[str]:
        return list(self.boards_by_name)

    def config(self, name: str) -> BoardConfig:
        board = self.boards_by_name.get(name)
        if board is None:
            raise HTTPException(status_code=404, detail=f"没有叫 {name!r} 的看板")
        return board

    def data(self, name: str) -> BoardData:
        with self.lock:
            if name not in self.loaded:
                self.loaded[name] = BoardData(self.config(name), self.cache_dir)
            data = self.loaded[name]
        try:
            data.ensure_ready()
        except DataError as exc:
            raise HTTPException(404, detail=str(exc)) from exc
        return data

    def close(self) -> None:
        for data in self.loaded.values():
            data.close()
        self.loaded.clear()


def media_url(path: str, board: BoardConfig) -> str:
    return "media?path=" + urllib.parse.quote(
        (resolve_path(path, board.media_roots) if not Path(path).is_absolute() else None) or path, safe=""
    )


def page_url(route: str, **params: str | int | None) -> str:
    pairs = [(key, value) for key, value in params.items()
             if value is not None and (value != "" or key == "where")]
    query = urllib.parse.urlencode(pairs)
    return f"{route}?{query}" if query else route


def int_param(params: dict[str, str], key: str, default: int) -> int:
    try:
        return int(params.get(key, default))
    except ValueError:
        return default


def browse_state(
    params: dict[str, str], board: BoardConfig,
) -> tuple[dict[str, str | int | None], TempJoin | None]:
    where = params.get("where", board.default_filter)
    paths = {key: params.get(f"tj_{key}", "").strip() if "clear_join" not in params else ""
             for key in ("path", "left", "right")}
    temp_join = TempJoin(paths["path"], paths["left"], paths["right"]) if all(paths.values()) else None
    return {
        "where": where if ("where" in params or where) else None,
        "sort": params.get("sort", ""),
        "dir": "desc" if params.get("dir") == "desc" else "asc",
        "page": max(1, int_param(params, "page", 1)),
        "size": max(1, min(MAX_PAGE_SIZE, int_param(params, "size", DEFAULT_PAGE_SIZE))),
        "filters": params.get("filters", ""),
        **{f"tj_{key}": value for key, value in paths.items()},
    }, temp_join


def read_filters(encoded: str, fields: list[Field]) -> tuple[FieldFilter, ...]:
    if not encoded:
        return ()
    known = {field.label for field in fields}
    try:
        entries = json.loads(encoded)
        if not isinstance(entries, list):
            raise ValueError
        conditions = []
        for entry in entries:
            if not isinstance(entry, list) or len(entry) != 3 or not all(isinstance(part, str) for part in entry):
                raise ValueError
            field, operator, value = entry
            if field not in known or operator not in ("eq", "contains"):
                raise ValueError
            conditions.append(FieldFilter(field, operator, value))
    except ValueError as exc:
        raise DataError("字段筛选条件无效，请清除条件后重新选择。") from exc
    return tuple(conditions)


def create_router(registry: BoardRegistry) -> APIRouter:
    templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
    templates.env.globals.update(
        media_url=media_url, page_url=page_url, cell_text=cell_text, pretty=pretty, collect_media=collect_media,
        projects=registry.projects, ungrouped_boards=registry.ungrouped,
    )
    router = APIRouter()

    @router.get("/")
    def index() -> RedirectResponse:
        return RedirectResponse(page_url("list", board=registry.names[0]), status_code=302)

    @router.get("/list", response_class=HTMLResponse)
    def list_page(request: Request) -> HTMLResponse:
        params = dict(request.query_params)
        name = params.get("board") or registry.names[0]
        board = registry.config(name)
        data = registry.data(name)
        state, temp_join = browse_state(params, board)
        fields = data.main_fields()
        rows = []
        columns = []
        total = 0
        page_count = 1
        error = None
        try:
            filters = read_filters(str(state["filters"]), fields)
            result = data.query(
                where=str(state["where"] or ""), sort=str(state["sort"]),
                descending=state["dir"] == "desc", page=int(state["page"]), page_size=int(state["size"]),
                temp_join=temp_join, filters=filters,
            )
        except DataError as exc:
            error = str(exc)
            result = None
        has_extra_audio = False
        if result is not None:
            total, page_count = result.total, result.page_count
            parsed = [(record["row_id"], parse_raw(record["raw"])) for record in result.rows]
            if parsed:
                sample = parsed[0][1]
                names = (board.list_columns or list(sample)[:DEFAULT_LIST_COLUMN_COUNT]
                         if isinstance(sample, dict) else [])
                columns = [{"name": column, "missing": bool(sample) and column not in sample} for column in names]
                for row_id, raw in parsed:
                    tree = build_tree(raw, media_fields=board.media_fields)
                    nodes = {node.label: node for node in tree.children} if isinstance(raw, dict) else {}
                    cells = [(nodes.get(column), collect_media(nodes[column]) if column in nodes else [])
                             for column in names]
                    extra_audio = [item for item in collect_media(tree)
                                   if item.kind == "audio" and not any(
                                       item.field_path == col or item.field_path.startswith((f"{col}.", f"{col}["))
                                       for col in names
                                   )]
                    has_extra_audio = has_extra_audio or bool(extra_audio)
                    case = path_value(raw, board.review_group.case) if board.review_group else None
                    rows.append({"row_id": row_id, "case": case, "cells": cells,
                                 "extra_audio": extra_audio, "raw": raw})
        reset = {**state, "filters": "", "where": "", "page": 1}
        return templates.TemplateResponse(request, "list.html", {
            "board": board, "fields": fields, "state": state, "rows": rows, "columns": columns, "error": error,
            "total": total, "page_count": page_count, "has_extra_audio": bool(rows) and has_extra_audio,
            "back_url": page_url("list", board=name, **state), "clear_url": page_url("list", board=name, **reset),
        })

    @router.get("/filter-values")
    def filter_values(board: str, field: str) -> list[str]:
        data = registry.data(board)
        if field not in {option.label for option in data.main_fields()}:
            raise HTTPException(404, detail="没有这个筛选字段")
        return data.filter_values(field)

    @router.get("/detail", response_class=HTMLResponse)
    def detail_page(request: Request) -> HTMLResponse:
        params = dict(request.query_params)
        name = params.get("board") or registry.names[0]
        board = registry.config(name)
        data = registry.data(name)
        state, temp_join = browse_state(params, board)
        row_id = int_param(params, "row", 0)
        group = board.review_group
        variant = params.get("variant", "")
        prev_id = next_id = position = None
        total = 0
        error = None
        records = []
        try:
            if group:
                records = data.case_rows(row_id, temp_join)
            else:
                row = data.row_by_id(row_id, temp_join)
                records = [row] if row is not None else []
            where, sort = str(state["where"] or ""), str(state["sort"])
            filters = read_filters(str(state["filters"]), data.main_fields())
            prev_id, next_id, position = data.neighbors(
                row_id, where=where, sort=sort, descending=state["dir"] == "desc",
                temp_join=temp_join, filters=filters,
            )
            total = data.query(where=where, page_size=1, temp_join=temp_join, filters=filters).total
        except DataError as exc:
            error = str(exc)

        if not records and error is None:
            raise HTTPException(404, detail=f"没有第 {row_id} 行")

        variants: dict[str, tuple[str, list[tuple[dict, object, str]]]] = {}
        case_label = None
        anchor_variant = ""
        for record in records:
            raw = parse_raw(record["raw"])
            if group:
                case_label = pretty(path_value(raw, group.case))
                value = path_value(raw, group.variant)
                key, label = json.dumps(value, ensure_ascii=False), pretty(value) if value is not None else "未填写"
                system_value = path_value(raw, group.system)
                system = pretty(system_value) if system_value is not None else "未填写系统"
                if record["row_id"] == row_id:
                    anchor_variant = key
            else:
                key, label, system = "", "", ""
            variants.setdefault(key, (label, []))[1].append((record, raw, system))
        active = variant if variant in variants else anchor_variant
        systems: dict[str, list[dict[str, object]]] = {}
        if variants:
            for record, raw, system in variants[active][1]:
                systems.setdefault(system, []).append(record_panel(data, board, record, raw, temp_join))

        return templates.TemplateResponse(request, "detail.html", {
            "board": board, "state": state, "row_id": row_id, "systems": systems,
            "case_label": case_label, "variants": variants, "active": active,
            "prev_id": prev_id, "next_id": next_id, "position": position, "total": total,
            "featured": set(board.featured_fields), "error": error,
            "list_url": page_url("list", board=name, **state),
            "back_url": page_url("detail", board=name, row=row_id, variant=variant, **state),
        })

    @router.get("/field-value")
    def field_value(board: str, alias: str, row: int, parts: str) -> JSONResponse:
        if registry.config(board).file_by_alias(alias) is None:
            return JSONResponse({"message": "只能编辑配置中的源文件。"}, status_code=404)
        records = registry.data(board).rows_by_ids(alias, [row])
        if not records:
            return JSONResponse({"message": "这一行已不存在，请刷新页面。"}, status_code=404)
        try:
            path = json.loads(parts)
            if not isinstance(path, list) or not path or any(type(part) not in (str, int) for part in path):
                raise ValueError
            value = field_at(parse_raw(records[0]["raw"]), path)
            serialized = json_text(value)
        except (KeyError, IndexError, ValueError):
            return JSONResponse({"message": "字段不存在或不是有效的 JSON 值。"}, status_code=400)
        return JSONResponse({"value": serialized})

    @router.post("/edit")
    def edit_field(edit: FieldEdit) -> JSONResponse:
        board = registry.config(edit.board)
        source = board.file_by_alias(edit.alias)
        if source is None:
            return JSONResponse({"message": "只能编辑配置中的源文件。"}, status_code=404)
        path = ""
        for segment in edit.path:
            path += (("." if path else "") + segment) if isinstance(segment, str) else f"[{segment}]"
        try:
            write_field(Path(source.path), edit, board.review_field(path, edit.path[-1]))
        except EditConflict as exc:
            return JSONResponse({"message": str(exc)}, status_code=409)
        except EditError as exc:
            return JSONResponse({"message": str(exc)}, status_code=400)
        except OSError:
            return JSONResponse({
                "message": f"保存失败。无法写入源文件 {Path(source.path).name}，请检查文件和目录权限。"
            }, status_code=400)
        return JSONResponse({"message": "已写回源文件。"})

    @router.post("/refresh")
    def refresh_board(board: str = Form(...), back: str = Form("")) -> RedirectResponse:
        try:
            registry.data(board).refresh()
        except DataError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        target = back if back.partition("?")[0] in {"list", "detail"} else page_url("list", board=board)
        return RedirectResponse(target, status_code=303)

    return router


def record_panel(
    data: BoardData, board: BoardConfig, record: dict[str, object], raw: object, temp_join: TempJoin | None,
) -> dict[str, object]:
    tree = build_tree(raw, media_fields=board.media_fields)
    media = collect_media(tree)
    if isinstance(raw, dict) and board.media_fields:
        seen = {(item.field_path, item.path) for item in media}
        media += [item for item in declared_media(raw, board.media_fields)
                  if (item.field_path, item.path) not in seen]
    joins = []
    for join in board.joins:
        ids = record.get(f"{join.right_alias}_ids")
        linked = data.rows_by_ids(join.right_alias, ids) if ids else []
        alias = join.right_alias if board.file_by_alias(join.right_alias) else ""
        joins.append((f"{join.left_alias} → {join.right_alias}", linked, alias))
    if temp_join is not None:
        ids = record.get(temp_join.column)
        linked = data.temp_rows_by_ids(temp_join, ids) if ids else []
        joins.append((f"临时关联 {Path(temp_join.path).name}", linked, ""))
    groups = [{
        "title": title, "alias": alias,
        "rows": [{"row_id": row["row_id"],
                  "tree": build_tree(parse_raw(row["raw"]), media_fields=board.media_fields)}
                 for row in linked],
    } for title, linked, alias in joins]
    return {"row_id": record["row_id"], "tree": tree, "media": media, "groups": groups}
