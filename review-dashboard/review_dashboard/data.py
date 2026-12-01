"""DuckDB 数据层：读文件、字段发现、关联、筛选、排序、分页。

每个文件读成磁盘库（cache/<看板名>.duckdb）里的一张表，两列：
  row_id  自增整数，与文件行序一致（实测 5000 行零错位）
  raw     整行原始 JSON

读取统一用 read_json(..., records='false', auto_detect=false, columns={'raw':'JSON'})——
records='false' 是关键：对象行和数组行都按原样落进一列 raw，不会被展开成字段。
（不加这个参数时对象行会被当成"字段映射到 raw 列"，取不到 raw 键就整列 NULL。）

字段一律通过 raw 的 JSON 路径访问，所以带连字符的字段名（直接写成 JSON 路径）
天然没有 SQL 引号问题。
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from .config import BoardConfig, Join
from .edit import file_version

def read_opts(path: str) -> str:
    """区分「顶层 JSON 数组」和「每行一条的 JSONL」。

    只看开头 64KB：`[` 开头且第一行不是完整 JSON（例如只有 `[`、或 `[{"a":`
    这种跨行数组）才按顶层数组读；第一行本身就是完整 JSON 且有后续行，那是
    每行一个数组/对象的 JSONL。
    """
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            sample = fh.read(65536)
    except OSError:
        # 交给 read_json 自己报错，这里不提前打断
        sample = ""
    text = sample.lstrip("﻿ \t\r\n")
    fmt = "newline_delimited"
    if text.startswith("["):
        lines = [line for line in text.splitlines() if line.strip()]
        first_is_complete_json = False
        if len(lines) >= 2:
            try:
                json.loads(lines[0])
                first_is_complete_json = True
            except json.JSONDecodeError:
                pass
        if not first_is_complete_json:
            fmt = "array"
    return f"format='{fmt}', records='false', auto_detect=false, columns={{'raw':'JSON'}}"
DISCOVERY_SAMPLE_ROWS = 100
DEFAULT_PAGE_SIZE = 50
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DataError(Exception):
    """数据层出错。消息一律中文，直接显示给用户。"""


@dataclass(frozen=True)
class Field:
    """一个可选字段：显示名 + 取值用的 SQL 表达式。"""

    label: str
    expr: str
    is_multi: bool = False  # 通配路径（数组元素），取出来是列表


@dataclass(frozen=True)
class FieldFilter:
    field: str
    operator: str
    value: str


@dataclass(frozen=True)
class Page:
    total: int
    rows: list[dict]
    page: int
    page_size: int

    @property
    def page_count(self) -> int:
        return max(1, -(-self.total // self.page_size))


@dataclass(frozen=True)
class TempJoin:
    """页面上填的临时关联：目标是任意文件路径，不在配置里。

    按 PLAN 确认的决定，路径不校验。
    """

    path: str
    left_field: str
    right_field: str
    alias: str = "temp"

    @property
    def column(self) -> str:
        return f"{self.alias}_ids"


def quote_ident(name: str) -> str:
    """表名/列名加双引号，内部双引号翻倍。"""
    return '"' + name.replace('"', '""') + '"'


def _quote_json_path(path: str) -> str:
    """把字段路径转成 DuckDB JSON 路径字面量（单引号翻倍防注入）。"""
    return "'" + path.replace("'", "''") + "'"


def field_expr(path: str, table_alias: str = "") -> str:
    """字段路径 → 取值 SQL 表达式。

    path 形如 idx / ratings.prosody.score / [*].source_path
    """
    raw = f"{table_alias}.raw" if table_alias else "raw"
    return f"json_extract({raw}, {_quote_json_path(_to_json_path(path))})"


def _to_json_path(path: str) -> str:
    """字段路径 → JSON 路径（$ 开头）。"""
    if path.startswith("$"):
        return path
    if path.startswith("["):
        return "$" + path
    return "$." + path


def scalar_expr(path: str, table_alias: str = "") -> str:
    """取标量值（去掉 JSON 的引号），用于筛选和排序比较。"""
    raw = f"{table_alias}.raw" if table_alias else "raw"
    return f"json_extract_string({raw}, {_quote_json_path(_to_json_path(path))})"


# ---------------------------------------------------------------- 字段发现


def _walk(node: object, prefix: str, out: set[tuple[str, bool]], in_array: bool) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else key
            _walk(value, path, out, in_array)
    elif isinstance(node, list):
        path = f"{prefix}[*]" if prefix else "[*]"
        if not node:
            out.add((path, True))
            return
        scalars = [v for v in node if not isinstance(v, (dict, list))]
        if scalars:
            out.add((path, True))
        for value in node:
            if isinstance(value, (dict, list)):
                _walk(value, path, out, True)
    else:
        if prefix:
            out.add((prefix, in_array))


def discover_fields(lines: list[str]) -> list[Field]:
    """从若干行 JSON 文本里递归收集字段路径。

    对象 → a.b；数组 → [*].source_path 这种通配路径。跨行取并集。
    """
    found: set[tuple[str, bool]] = set()
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            _walk(json.loads(line), "", found, False)
        except json.JSONDecodeError:
            continue
    return [
        Field(label=path, expr=field_expr(path), is_multi=is_multi)
        for path, is_multi in sorted(found)
    ]


# ---------------------------------------------------------------- 建表


def _read_head(path: str, limit: int) -> list[str]:
    lines: list[str] = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            lines.append(line)
            if len(lines) >= limit:
                break
    return lines


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class BoardData:
    """一个看板的数据：每个 data_file 一张表，joins 结果一张视图。

    库文件放 cache/<看板名>.duckdb。源文件比库新就重建。
    """

    def __init__(self, board: BoardConfig, cache_dir: str | Path):
        self.board = board
        self.cache_dir = Path(cache_dir)
        self.db_path = self.cache_dir / f"{_safe_filename(board.name)}.duckdb"
        self._con: duckdb.DuckDBPyConnection | None = None
        self._fields: dict[str, list[Field]] = {}
        self.source_versions: tuple[tuple[int, int, int, int, int], ...] = ()
        # DuckDB 的 Python 连接不是线程安全的：多线程共用同一游标会串台
        # （实测并发请求互相读到对方的结果，还报 KeyError: 'row_id'）。
        # 每次查询开独立 cursor，建表/重建期间用锁挡住查询。
        self._lock = threading.RLock()

    # ---------- 生命周期

    def ensure_ready(self, force: bool = False) -> None:
        with self._lock:
            try:
                versions = tuple(file_version(Path(source.path).stat()) for source in self.board.data_files)
            except FileNotFoundError as exc:
                raise DataError(f"数据文件不存在：{exc.filename}") from exc
            if self._con is not None and not force and versions == self.source_versions:
                return
            if self._con is not None:
                self._con.close()
                self._con = None
            cache_mtime = self.db_path.stat().st_mtime_ns if self.db_path.exists() else -1
            cache_is_old = any(version[3] > cache_mtime for version in versions)
            if force or cache_is_old or (self.source_versions and versions != self.source_versions):
                self._build()
            self._con = duckdb.connect(str(self.db_path), read_only=True)
            self.source_versions = versions
            self._fields.clear()

    def refresh(self) -> None:
        """强制重建缓存（"刷新"按钮）。"""
        self.ensure_ready(force=True)

    def close(self) -> None:
        with self._lock:
            if self._con is not None:
                self._con.close()
                self._con = None

    def _build(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".building-", dir=self.cache_dir) as staging:
            pending = Path(staging) / self.db_path.name
            try:
                with duckdb.connect(str(pending)) as con:
                    for data_file in self.board.data_files:
                        table = quote_ident(data_file.alias)
                        source = _sql_literal(data_file.path)
                        con.execute(
                            f"CREATE TABLE {table} AS SELECT (row_number() OVER ()) - 1 AS row_id, raw "
                            f"FROM read_json({source}, {read_opts(data_file.path)})"
                        )
                        con.execute(
                            f"CREATE UNIQUE INDEX {quote_ident(data_file.alias + '_pk')} ON {table}(row_id)"
                        )
                    self._create_join_views(con)
            except duckdb.Error as exc:
                raise DataError(f"建立数据缓存失败：{exc}") from exc
            pending.replace(self.db_path)

    def _create_join_views(self, con: duckdb.DuckDBPyConnection) -> None:
        for join in self.board.joins:
            con.execute(build_join_sql(join, as_view=True))

    # ---------- 字段

    def fields(self, alias: str) -> list[Field]:
        """某个文件可选字段（读前 100 行发现）。"""
        if alias not in self._fields:
            data_file = self.board.file_by_alias(alias)
            if data_file is None:
                raise DataError(f"未知的数据别名：{alias}")
            self._fields[alias] = discover_fields(
                _read_head(data_file.path, DISCOVERY_SAMPLE_ROWS)
            )
        return self._fields[alias]

    def main_fields(self) -> list[Field]:
        return self.fields(self.board.main_alias)

    # ---------- 查询

    @property
    def con(self) -> duckdb.DuckDBPyConnection:
        self.ensure_ready()
        assert self._con is not None
        return self._con

    def relation_name(self) -> str:
        """当前看板查询用的关系名：有 join 就用最后一个 join 的结果，否则主表。"""
        if self.board.joins:
            return self.board.joins[-1].result_alias
        return self.board.main_alias

    def join_aliases(self) -> list[str]:
        """每个 join 在结果里的关联列名。"""
        return [join_column(j) for j in self.board.joins]

    def query(
        self,
        where: str = "",
        sort: str = "",
        descending: bool = False,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
        temp_join: TempJoin | None = None,
        filters: tuple[FieldFilter, ...] = (),
    ) -> Page:
        relation, prelude, where_sql, values = self.filtered_query(where, filters, temp_join)
        order_sql = self.sort_clause(sort, descending)
        qualification = self.case_qualification(order_sql)
        page = max(1, page)
        page_size = max(1, page_size)
        selected = f"FROM {relation} {where_sql} {qualification}"
        total = self._scalar(f"{prelude}SELECT count(*) FROM (SELECT row_id {selected})", where, values)
        rows = self._fetch_dicts(
            f"{prelude}SELECT * {selected} {order_sql} LIMIT {page_size} OFFSET {(page - 1) * page_size}",
            where, values,
        )
        return Page(total=total, rows=rows, page=page, page_size=page_size)

    def filtered_query(
        self, where: str, filters: tuple[FieldFilter, ...], temp_join: TempJoin | None,
    ) -> tuple[str, str, str, list[str]]:
        relation, prelude = self._relation_with_temp(temp_join)
        clauses = [f"({where}\n)"] if where.strip() else []
        values: list[str] = []
        for condition in filters:
            expr = scalar_expr(condition.field)
            if "[*]" in condition.field and condition.operator == "eq":
                clause = f"list_contains({expr}, ?)"
            elif "[*]" in condition.field:
                clause = f"EXISTS (SELECT 1 FROM UNNEST({expr}) AS options(item) WHERE contains(item, ?))"
            else:
                clause = f"{expr} = ?" if condition.operator == "eq" else f"contains({expr}, ?)"
            clauses.append(clause)
            values.append(condition.value)
        return relation, prelude, "WHERE " + " AND ".join(clauses) if clauses else "", values

    def filter_values(self, field: str) -> list[str]:
        expr = scalar_expr(field)
        values = f"unnest({expr})" if "[*]" in field else expr
        sql = (f"SELECT DISTINCT value FROM (SELECT {values} AS value "
               f"FROM (SELECT raw FROM {quote_ident(self.board.main_alias)} LIMIT 1000)) "
               "WHERE length(value) BETWEEN 1 AND 160 ORDER BY value LIMIT 40")
        return [row["value"] for row in self._fetch_dicts(sql, "")]

    def sort_clause(self, sort: str, descending: bool) -> str:
        direction = "DESC" if descending else "ASC"
        prefix = f"{scalar_expr(sort)} {direction} NULLS LAST, " if sort.strip() else ""
        return f"ORDER BY {prefix}row_id {direction}"

    def case_qualification(self, order_sql: str) -> str:
        group = self.board.review_group
        if group is None:
            return ""
        case = field_expr(group.case)
        return (f"QUALIFY row_number() OVER (PARTITION BY {case}, "
                f"CASE WHEN {case} IS NULL OR {case} = 'null'::JSON THEN row_id END {order_sql}) = 1")

    def case_match(self, row_id: int, relation: str) -> str:
        group = self.board.review_group
        if group is None:
            return f"row_id = {int(row_id)}"
        case = field_expr(group.case)
        return (f"row_id = {int(row_id)} OR ({case} <> 'null'::JSON AND {case} = "
                f"(SELECT {case} FROM {relation} WHERE row_id = {int(row_id)}))")

    def case_rows(self, row_id: int, temp_join: TempJoin | None) -> list[dict]:
        relation, prelude = self._relation_with_temp(temp_join)
        target = self.case_match(row_id, relation)
        return self._fetch_dicts(f"{prelude}SELECT * FROM {relation} WHERE {target} ORDER BY row_id", "")

    def row_by_id(self, row_id: int, temp_join: TempJoin | None = None) -> dict | None:
        relation, prelude = self._relation_with_temp(temp_join)
        sql = f"{prelude}SELECT * FROM {relation} WHERE row_id = {int(row_id)}"
        rows = self._fetch_dicts(sql, "")
        return rows[0] if rows else None

    def neighbors(
        self,
        row_id: int,
        where: str = "",
        sort: str = "",
        descending: bool = False,
        temp_join: TempJoin | None = None,
        filters: tuple[FieldFilter, ...] = (),
    ) -> tuple[int | None, int | None, int | None]:
        relation, prelude, where_sql, values = self.filtered_query(where, filters, temp_join)
        order_sql = self.sort_clause(sort, descending)
        qualification = self.case_qualification(order_sql)
        cte_prefix = f"{prelude.rstrip()}, " if prelude else "WITH "
        target = self.case_match(row_id, relation)
        sql = f"""{cte_prefix}ordered AS (
            SELECT row_id, raw,
                   lag(row_id) OVER ({order_sql}) AS prev_id,
                   lead(row_id) OVER ({order_sql}) AS next_id,
                   row_number() OVER ({order_sql}) AS position
            FROM (SELECT * FROM {relation} {where_sql} {qualification})
        ) SELECT prev_id, next_id, position FROM ordered WHERE {target}"""
        rows = self._fetch_dicts(sql, where, values)
        if not rows:
            return None, None, None
        row = rows[0]
        return row["prev_id"], row["next_id"], row["position"]

    def rows_by_ids(self, alias: str, row_ids: list[int]) -> list[dict]:
        """按 row_id 列表取某个文件的行（详情页渲染关联记录用）。"""
        if not row_ids:
            return []
        ids = ", ".join(str(int(i)) for i in row_ids)
        sql = (
            f"SELECT row_id, raw FROM {quote_ident(alias)} "
            f"WHERE row_id IN ({ids}) ORDER BY row_id"
        )
        return self._fetch_dicts(sql, "")

    def temp_rows_by_ids(self, temp_join: TempJoin, row_ids: list[int]) -> list[dict]:
        """临时关联的目标行（直接从文件读，不建表）。"""
        if not row_ids:
            return []
        ids = ", ".join(str(int(i)) for i in row_ids)
        sql = (
            f"SELECT row_id, raw FROM ({_temp_source_sql(temp_join)}) "
            f"WHERE row_id IN ({ids}) ORDER BY row_id"
        )
        return self._fetch_dicts(sql, "")

    # ---------- 内部

    def _relation_with_temp(self, temp_join: TempJoin | None) -> tuple[str, str]:
        """返回 (查询用关系表达式, CTE 前缀)。

        临时关联叠在配置关联之上，只在本次查询生效；目标文件用 read_json 现读，不建表。
        """
        base = quote_ident(self.relation_name())
        if temp_join is None:
            return base, ""
        column = quote_ident(temp_join.column)
        cte = f"""{quote_ident('__temp_joined__')} AS (
            SELECT l.*, r.{column}
            FROM {base} l
            LEFT JOIN (
                SELECT {scalar_expr(temp_join.right_field)} AS join_key,
                       list(row_id) AS {column}
                FROM ({_temp_source_sql(temp_join)})
                WHERE {scalar_expr(temp_join.right_field)} IS NOT NULL
                GROUP BY 1
            ) r ON {scalar_expr(temp_join.left_field, 'l')} = r.join_key
        )"""
        return quote_ident("__temp_joined__"), f"WITH {cte} "

    def _scalar(self, sql: str, where: str, values: list[str] | None = None) -> int:
        rows, _ = self._run(sql, where, values)
        return int(rows[0][0])

    def _fetch_dicts(self, sql: str, where: str, values: list[str] | None = None) -> list[dict]:
        rows, names = self._run(sql, where, values)
        return [dict(zip(names, row)) for row in rows]

    def _run(self, sql: str, where: str, values: list[str] | None = None) -> tuple[list[tuple], list[str]]:
        """在独立 cursor 上执行并取完结果，避免多线程共用游标串台。"""
        with self._lock, self.con.cursor() as cursor:
            try:
                if ";" in where:
                    statements = cursor.extract_statements(sql)
                    if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
                        raise DataError("高级筛选只接受单条查询的 WHERE 条件。")
                cursor.execute(sql, values)
                names = [d[0] for d in cursor.description]
                return cursor.fetchall(), names
            except duckdb.Error as exc:
                hint = f"筛选条件有问题：{where}\n" if where.strip() else ""
                raise DataError(f"{hint}{exc}") from exc


def join_column(join: Join) -> str:
    """一个 join 在结果表里的关联列名。"""
    return f"{join.right_alias}_ids"


def _temp_source_sql(temp_join: TempJoin) -> str:
    """临时关联的目标：直接 read_json 现读，带 row_id。"""
    return (
        f"SELECT (row_number() OVER ()) - 1 AS row_id, raw "
        f"FROM read_json({_sql_literal(temp_join.path)}, {read_opts(temp_join.path)})"
    )


def build_join_sql(join: Join, as_view: bool) -> str:
    """生成一步关联的 SQL（LEFT JOIN + list() 聚合成 row_id 数组）。

    关联结果不物理展开，只挂一列"目标行 row_id 列表"，无匹配为 NULL。
    """
    left = quote_ident(join.left_alias)
    right = quote_ident(join.right_alias)
    column = quote_ident(join_column(join))
    body = f"""SELECT l.*, r.{column}
        FROM {left} l
        LEFT JOIN (
            SELECT {scalar_expr(join.right_field)} AS join_key,
                   list(row_id) AS {column}
            FROM {right}
            WHERE {scalar_expr(join.right_field)} IS NOT NULL
            GROUP BY 1
        ) r ON {scalar_expr(join.left_field, 'l')} = r.join_key"""
    if as_view:
        return f"CREATE VIEW {quote_ident(join.result_alias)} AS {body}"
    return f"{quote_ident(join.result_alias)} AS ({body})"


def _safe_filename(name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
    return safe if safe == name else f"{safe}-{hashlib.sha256(name.encode()).hexdigest()[:12]}"
