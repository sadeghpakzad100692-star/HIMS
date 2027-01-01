"""SQL Server data access, schema introspection, View-to-Base-Table discovery, and CRUD engine."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from .models import ColumnMeta, ConnectionProfile


class DatabaseError(RuntimeError):
    """Raised when a SQL Server connection, introspection, or query fails."""


@dataclass(slots=True)
class PageResult:
    """Paginated query output for a table or view."""

    rows: list[dict[str, Any]]
    total: int
    page: int
    per_page: int
    total_pages: int


_SAFE_IDENT_PART_RE = re.compile(r"[\[\]]")


def quote_ident(name: str) -> str:
    """Safely bracket-quote a SQL Server identifier after verifying non-empty."""
    cleaned = name.strip()
    if not cleaned:
        raise DatabaseError("نام شناسه SQL نمی‌تواند خالی باشد.")
    # Escape closing brackets per T-SQL QUOTENAME rules
    escaped = cleaned.replace("]", "]]")
    return f"[{escaped}]"


def full_object_sql(schema_name: str, object_name: str) -> str:
    return f"{quote_ident(schema_name)}.{quote_ident(object_name)}"


def detect_odbc_driver() -> str:
    """Find the best installed Microsoft SQL Server ODBC driver."""
    try:
        import pyodbc  # type: ignore[import-not-found]
    except ImportError as exc:
        raise DatabaseError(
            "کتابخانه pyodbc نصب نیست. لطفاً 'pip install pyodbc' را اجرا کنید."
        ) from exc

    drivers = list(pyodbc.drivers())
    preferred = [
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
        "ODBC Driver 13 for SQL Server",
        "SQL Server Native Client 11.0",
        "SQL Server",
    ]
    for candidate in preferred:
        if candidate in drivers:
            return candidate
    for drv in drivers:
        if "SQL Server" in drv:
            return drv
    return "ODBC Driver 18 for SQL Server"


def default_pyodbc_connector(profile: ConnectionProfile) -> Any:
    """Open a live pyodbc connection to Microsoft SQL Server."""
    try:
        import pyodbc  # type: ignore[import-not-found]
    except ImportError as exc:
        raise DatabaseError(
            "کتابخانه pyodbc نصب نیست. لطفاً 'pip install pyodbc' را اجرا کنید."
        ) from exc

    driver = profile.driver.strip() or detect_odbc_driver()
    conn_str = profile.build_connection_string(detected_driver=driver)
    try:
        return pyodbc.connect(conn_str, timeout=10)
    except Exception as exc:
        raise DatabaseError(f"خطا در اتصال به SQL Server: {exc}") from exc


def coerce_column_value(col: ColumnMeta, raw_value: Any) -> Any:
    """Convert raw UI input into a typed SQL Server parameter value."""
    if raw_value is None:
        if not col.nullable and col.default_value is None and not col.is_boolean:
            raise ValueError(f"فیلد «{col.name}» نمی‌تواند خالی باشد.")
        return None

    if col.is_boolean:
        if isinstance(raw_value, bool):
            return 1 if raw_value else 0
        txt = str(raw_value).strip().lower()
        return 1 if txt in {"1", "true", "yes", "on", "بله"} else 0

    txt = str(raw_value).strip()
    if txt == "":
        if col.nullable:
            return None
        if col.default_value is not None:
            return None
        raise ValueError(f"فیلد «{col.name}» الزامی است.")

    if col.is_integer:
        try:
            return int(txt)
        except ValueError as exc:
            raise ValueError(f"فیلد «{col.name}» باید عدد صحیح باشد.") from exc

    if col.is_float:
        try:
            return float(txt)
        except ValueError as exc:
            raise ValueError(f"فیلد «{col.name}» باید عدد معتبر باشد.") from exc

    if col.max_length and col.max_length > 0 and len(txt) > col.max_length:
        raise ValueError(
            f"طول فیلد «{col.name}» نباید بیشتر از {col.max_length} کاراکتر باشد."
        )

    return txt


class SqlServerRepository:
    """High-level SQL Server client for HIMS metadata discovery and CRUD execution."""

    def __init__(
        self,
        profile: ConnectionProfile,
        connector: Callable[[ConnectionProfile], Any] | None = None,
    ) -> None:
        self.profile = profile
        self._connector = connector or default_pyodbc_connector

    def _connect(self) -> Any:
        return self._connector(self.profile)

    def test_connection(self) -> str:
        """Verify SQL Server connectivity and return server version summary."""
        try:
            with self._connect() as conn:
                cur = conn.cursor()
                row = cur.execute("SELECT @@VERSION").fetchone()
                return str(row[0]).splitlines()[0] if row else "Connected to SQL Server"
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"اتصال به SQL Server برقرار نشد: {exc}") from exc

    def list_tables(self) -> list[tuple[str, str]]:
        """List all base tables as (schema_name, table_name)."""
        sql = """
            SELECT TABLE_SCHEMA, TABLE_NAME
            FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_TYPE = 'BASE TABLE'
            ORDER BY TABLE_SCHEMA, TABLE_NAME
        """
        try:
            with self._connect() as conn:
                rows = conn.cursor().execute(sql).fetchall()
                return [(str(r[0]), str(r[1])) for r in rows]
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"خطا در دریافت لیست جداول: {exc}") from exc

    def list_views(self) -> list[tuple[str, str]]:
        """List all views as (schema_name, view_name)."""
        sql = """
            SELECT TABLE_SCHEMA, TABLE_NAME
            FROM INFORMATION_SCHEMA.VIEWS
            ORDER BY TABLE_SCHEMA, TABLE_NAME
        """
        try:
            with self._connect() as conn:
                rows = conn.cursor().execute(sql).fetchall()
                return [(str(r[0]), str(r[1])) for r in rows]
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"خطا در دریافت لیست ویوها: {exc}") from exc

    def suggest_view_base_tables(self, view_schema: str, view_name: str) -> list[tuple[str, str]]:
        """Inspect INFORMATION_SCHEMA.VIEW_TABLE_USAGE to suggest underlying base tables."""
        sql = """
            SELECT DISTINCT TABLE_SCHEMA, TABLE_NAME
            FROM INFORMATION_SCHEMA.VIEW_TABLE_USAGE
            WHERE VIEW_SCHEMA = ? AND VIEW_NAME = ?
            ORDER BY TABLE_SCHEMA, TABLE_NAME
        """
        try:
            with self._connect() as conn:
                rows = conn.cursor().execute(sql, (view_schema, view_name)).fetchall()
                return [(str(r[0]), str(r[1])) for r in rows]
        except Exception:
            return []

    def get_columns(self, schema_name: str, object_name: str) -> list[ColumnMeta]:
        """Return column metadata (including PK & Identity for tables) for a table or view."""
        sql = """
            SELECT
                c.COLUMN_NAME,
                c.DATA_TYPE,
                c.CHARACTER_MAXIMUM_LENGTH,
                c.NUMERIC_PRECISION,
                c.NUMERIC_SCALE,
                c.IS_NULLABLE,
                c.COLUMN_DEFAULT,
                ISNULL(COLUMNPROPERTY(OBJECT_ID(QUOTENAME(c.TABLE_SCHEMA) + '.' + QUOTENAME(c.TABLE_NAME)), c.COLUMN_NAME, 'IsIdentity'), 0) AS IS_IDENTITY,
                CASE WHEN pk.COLUMN_NAME IS NOT NULL THEN 1 ELSE 0 END AS IS_PRIMARY_KEY
            FROM INFORMATION_SCHEMA.COLUMNS c
            LEFT JOIN (
                SELECT ku.TABLE_SCHEMA, ku.TABLE_NAME, ku.COLUMN_NAME
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
                INNER JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE ku
                    ON tc.CONSTRAINT_NAME = ku.CONSTRAINT_NAME
                    AND tc.TABLE_SCHEMA = ku.TABLE_SCHEMA
                    AND tc.TABLE_NAME = ku.TABLE_NAME
                WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
            ) pk
                ON c.TABLE_SCHEMA = pk.TABLE_SCHEMA
                AND c.TABLE_NAME = pk.TABLE_NAME
                AND c.COLUMN_NAME = pk.COLUMN_NAME
            WHERE c.TABLE_SCHEMA = ? AND c.TABLE_NAME = ?
            ORDER BY c.ORDINAL_POSITION
        """
        try:
            with self._connect() as conn:
                rows = conn.cursor().execute(sql, (schema_name, object_name)).fetchall()
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(
                f"خطا در دریافت ستون‌های [{schema_name}].[{object_name}]: {exc}"
            ) from exc

        if not rows:
            raise DatabaseError(
                f"جدول یا ویو [{schema_name}].[{object_name}] پیدا نشد یا ستونی ندارد."
            )

        columns: list[ColumnMeta] = []
        for r in rows:
            is_pk = bool(r[8])
            columns.append(
                ColumnMeta(
                    name=str(r[0]),
                    data_type=str(r[1]).upper(),
                    max_length=int(r[2]) if r[2] is not None else None,
                    precision=int(r[3]) if r[3] is not None else None,
                    scale=int(r[4]) if r[4] is not None else None,
                    nullable=False if is_pk else (str(r[5]).upper() == "YES"),
                    default_value=str(r[6]) if r[6] is not None else None,
                    is_identity=bool(r[7]),
                    is_primary_key=is_pk,
                )
            )
        return columns

    def query_rows(
        self,
        schema_name: str,
        object_name: str,
        columns: list[ColumnMeta],
        page: int = 1,
        per_page: int = 25,
        search: str = "",
        sort_col: str | None = None,
        sort_dir: str = "ASC",
    ) -> PageResult:
        """Fetch paginated, searched, and sorted rows from a table or view."""
        if not columns:
            raise DatabaseError("فهرست ستون‌ها خالی است.")

        allowed_cols = [c.name for c in columns]
        safe_sort = sort_col if sort_col in allowed_cols else allowed_cols[0]
        safe_dir = "DESC" if str(sort_dir).upper() == "DESC" else "ASC"

        page = max(1, page)
        per_page = max(1, min(500, per_page))

        target = full_object_sql(schema_name, object_name)
        select_list = ", ".join(quote_ident(c) for c in allowed_cols)

        where_sql = ""
        where_params: list[Any] = []
        trimmed = search.strip()
        if trimmed:
            like = f"%{trimmed}%"
            clauses = " OR ".join(
                f"CAST({quote_ident(c)} AS NVARCHAR(MAX)) LIKE ?" for c in allowed_cols
            )
            where_sql = f" WHERE ({clauses})"
            where_params = [like] * len(allowed_cols)

        count_sql = f"SELECT COUNT(*) FROM {target}{where_sql}"

        try:
            with self._connect() as conn:
                cur = conn.cursor()
                total_row = cur.execute(count_sql, where_params).fetchone()
                total = int(total_row[0]) if total_row else 0
                total_pages = max(1, (total + per_page - 1) // per_page)
                if page > total_pages:
                    page = total_pages
                offset = (page - 1) * per_page

                data_sql = (
                    f"SELECT {select_list} FROM {target}{where_sql}"
                    f" ORDER BY {quote_ident(safe_sort)} {safe_dir}"
                    f" OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
                )
                raw_rows = cur.execute(data_sql, [*where_params, offset, per_page]).fetchall()
                rows: list[dict[str, Any]] = []
                for row in raw_rows:
                    rows.append(
                        {col_name: _format_cell(row[idx]) for idx, col_name in enumerate(allowed_cols)}
                    )
                return PageResult(
                    rows=rows,
                    total=total,
                    page=page,
                    per_page=per_page,
                    total_pages=total_pages,
                )
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"خطا در خواندن داده‌ها از {target}: {exc}") from exc

    def get_record(
        self,
        schema_name: str,
        table_name: str,
        columns: list[ColumnMeta],
        pk_col: str,
        pk_value: Any,
    ) -> dict[str, Any] | None:
        """Select a single row from a table by primary key."""
        col_names = [c.name for c in columns]
        if pk_col not in col_names:
            raise DatabaseError(f"ستون کلید اصلی '{pk_col}' در جدول یافت نشد.")

        target = full_object_sql(schema_name, table_name)
        select_list = ", ".join(quote_ident(c) for c in col_names)
        sql = f"SELECT {select_list} FROM {target} WHERE {quote_ident(pk_col)} = ?"

        try:
            with self._connect() as conn:
                row = conn.cursor().execute(sql, [pk_value]).fetchone()
                if row is None:
                    return None
                return {col_name: _format_cell(row[idx]) for idx, col_name in enumerate(col_names)}
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"خطا در واکشی رکورد: {exc}") from exc

    def insert_record(
        self,
        schema_name: str,
        table_name: str,
        columns: list[ColumnMeta],
        values: dict[str, Any],
    ) -> int:
        """Insert a new record into a SQL Server table."""
        insert_cols = [c for c in columns if not c.is_identity]
        if not insert_cols:
            raise DatabaseError("این جدول هیچ ستون قابل درج ندارد.")

        target = full_object_sql(schema_name, table_name)
        col_sql_parts: list[str] = []
        placeholders: list[str] = []
        params: list[Any] = []

        for col in insert_cols:
            raw_val = values.get(col.name)
            # Skip nullable/defaulted empty fields when not provided
            if (raw_val is None or str(raw_val).strip() == "") and col.default_value is not None and not col.is_boolean:
                continue
            coerced = coerce_column_value(col, raw_val)
            col_sql_parts.append(quote_ident(col.name))
            placeholders.append("?")
            params.append(coerced)

        if not col_sql_parts:
            sql = f"INSERT INTO {target} DEFAULT VALUES"
        else:
            sql = (
                f"INSERT INTO {target} ({', '.join(col_sql_parts)}) "
                f"VALUES ({', '.join(placeholders)})"
            )

        try:
            with self._connect() as conn:
                cur = conn.cursor()
                cur.execute(sql, params)
                affected = getattr(cur, "rowcount", 1)
                conn.commit()
                return int(affected if affected is not None else 1)
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"خطا در درج رکورد جدید: {exc}") from exc

    def update_record(
        self,
        schema_name: str,
        table_name: str,
        columns: list[ColumnMeta],
        pk_col: str,
        pk_value: Any,
        values: dict[str, Any],
    ) -> int:
        """Update an existing record in a SQL Server table by primary key."""
        update_cols = [c for c in columns if not c.is_identity and c.name != pk_col]
        if not update_cols:
            raise DatabaseError("این جدول ستونی برای ویرایش ندارد.")

        target = full_object_sql(schema_name, table_name)
        set_clauses: list[str] = []
        params: list[Any] = []
        for col in update_cols:
            if col.name not in values:
                continue
            coerced = coerce_column_value(col, values[col.name])
            set_clauses.append(f"{quote_ident(col.name)} = ?")
            params.append(coerced)

        if not set_clauses:
            return 0

        params.append(pk_value)
        sql = f"UPDATE {target} SET {', '.join(set_clauses)} WHERE {quote_ident(pk_col)} = ?"

        try:
            with self._connect() as conn:
                cur = conn.cursor()
                cur.execute(sql, params)
                affected = getattr(cur, "rowcount", 0)
                conn.commit()
                return int(affected if affected is not None else 0)
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"خطا در ویرایش رکورد: {exc}") from exc

    def delete_record(
        self,
        schema_name: str,
        table_name: str,
        pk_col: str,
        pk_value: Any,
    ) -> int:
        """Delete a record from a SQL Server table by primary key."""
        target = full_object_sql(schema_name, table_name)
        sql = f"DELETE FROM {target} WHERE {quote_ident(pk_col)} = ?"
        try:
            with self._connect() as conn:
                cur = conn.cursor()
                cur.execute(sql, [pk_value])
                affected = getattr(cur, "rowcount", 0)
                conn.commit()
                return int(affected if affected is not None else 0)
        except DatabaseError:
            raise
        except Exception as exc:
            raise DatabaseError(f"خطا در حذف رکورد: {exc}") from exc


def _format_cell(val: Any) -> Any:
    if val is None:
        return ""
    if hasattr(val, "isoformat"):
        return val.isoformat(sep=" ", timespec="seconds") if hasattr(val, "hour") else val.isoformat()
    return val
