"""Tests for HIMS models, workspace persistence, and SqlServerRepository CRUD & View logic."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from hims.db import (
    DatabaseError,
    SqlServerRepository,
    coerce_column_value,
    quote_ident,
)
from hims.models import (
    ColumnMeta,
    ConnectionProfile,
    HimsWorkspace,
    ManagedTableConfig,
    ManagedViewConfig,
    load_workspace,
    save_workspace,
)


class FakeCursor:
    """Minimal PEP-249 cursor recording SQL and parameters and returning configured rows."""

    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self._results: list[tuple[Any, ...]] = []
        self.rowcount: int = 1

    def execute(self, sql: str, params: list[Any] | tuple[Any, ...] = ()) -> FakeCursor:
        res, rc = self._handler(sql, list(params))
        self._results = res
        self.rowcount = rc
        return self

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._results)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._results[0] if self._results else None


class FakeConnection:
    """Context-managed fake SQL Server connection for unit testing."""

    def __init__(self, handler: Any) -> None:
        self.handler = handler
        self.committed = False
        self.queries: list[tuple[str, list[Any]]] = []

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def cursor(self) -> FakeCursor:
        def _wrapped(sql: str, params: list[Any]) -> tuple[list[tuple[Any, ...]], int]:
            self.queries.append((sql.strip(), params))
            return self.handler(sql, params)

        return FakeCursor(_wrapped)

    def commit(self) -> None:
        self.committed = True


def test_workspace_save_and_load_roundtrip(tmp_path: Path) -> None:
    ws_file = tmp_path / "hims_ws.json"
    ws = HimsWorkspace(
        connection=ConnectionProfile(
            server="sql.company.local",
            port=1433,
            database="HospitalDB",
            username="hims_admin",
            password="secret",
        ),
        managed_tables=[
            ManagedTableConfig(
                schema_name="dbo",
                table_name="Patients",
                display_name="بیماران",
                primary_key_column="PatientId",
            )
        ],
        managed_views=[
            ManagedViewConfig(
                view_schema="dbo",
                view_name="vw_ActivePatients",
                base_schema="dbo",
                base_table="Patients",
                view_key_column="PatientId",
                base_pk_column="PatientId",
                display_name="بیماران فعال",
            )
        ],
    )

    saved = save_workspace(ws, ws_file)
    assert saved == ws_file

    loaded = load_workspace(ws_file)
    assert loaded.connection.server == "sql.company.local"
    assert loaded.connection.database == "HospitalDB"
    assert len(loaded.managed_tables) == 1
    assert loaded.managed_tables[0].full_name == "dbo.Patients"
    assert len(loaded.managed_views) == 1
    assert loaded.managed_views[0].base_table == "Patients"


def test_quote_ident_and_coerce_values() -> None:
    assert quote_ident("My]Col") == "[My]]Col]"
    with pytest.raises(DatabaseError):
        quote_ident("   ")

    int_col = ColumnMeta(name="Age", data_type="INT", nullable=False)
    assert coerce_column_value(int_col, "42") == 42
    with pytest.raises(ValueError):
        coerce_column_value(int_col, "abc")

    bit_col = ColumnMeta(name="IsActive", data_type="BIT", nullable=False)
    assert coerce_column_value(bit_col, True) == 1
    assert coerce_column_value(bit_col, "false") == 0

    nullable_str = ColumnMeta(name="Notes", data_type="NVARCHAR", max_length=50, nullable=True)
    assert coerce_column_value(nullable_str, "   ") is None


def test_repository_crud_and_view_discovery() -> None:
    connections: list[FakeConnection] = []

    def handler(sql: str, params: list[Any]) -> tuple[list[tuple[Any, ...]], int]:
        norm = " ".join(sql.split()).upper()
        if "SELECT @@VERSION" in norm:
            return [("Microsoft SQL Server 2022",)], 1
        if "FROM INFORMATION_SCHEMA.TABLES" in norm:
            return [("dbo", "Patients")], 1
        if "FROM INFORMATION_SCHEMA.VIEWS" in norm:
            return [("dbo", "vw_Patients")], 1
        if "FROM INFORMATION_SCHEMA.VIEW_TABLE_USAGE" in norm:
            return [("dbo", "Patients")], 1
        if "FROM INFORMATION_SCHEMA.COLUMNS" in norm:
            return [
                ("Id", "int", None, 10, 0, "NO", None, 1, 1),
                ("FullName", "nvarchar", 100, None, None, "NO", None, 0, 0),
                ("IsActive", "bit", None, None, None, "NO", "((1))", 0, 0),
            ], 3
        if norm.startswith("SELECT COUNT(*)"):
            return [(1,)], 1
        if "OFFSET ? ROWS FETCH NEXT ? ROWS ONLY" in norm:
            return [(10, "Ali Rezaei", 1)], 1
        if norm.startswith("SELECT [ID], [FULLNAME], [ISACTIVE] FROM [DBO].[PATIENTS] WHERE [ID] = ?"):
            return [(10, "Ali Rezaei", 1)], 1
        if norm.startswith("INSERT INTO") or norm.startswith("UPDATE ") or norm.startswith("DELETE FROM"):
            return [], 1
        return [], 0

    def connector(_profile: ConnectionProfile) -> FakeConnection:
        c = FakeConnection(handler)
        connections.append(c)
        return c

    repo = SqlServerRepository(ConnectionProfile(database="HospitalDB"), connector=connector)

    assert "SQL Server 2022" in repo.test_connection()
    assert repo.list_tables() == [("dbo", "Patients")]
    assert repo.list_views() == [("dbo", "vw_Patients")]
    assert repo.suggest_view_base_tables("dbo", "vw_Patients") == [("dbo", "Patients")]

    cols = repo.get_columns("dbo", "Patients")
    assert [c.name for c in cols] == ["Id", "FullName", "IsActive"]
    assert cols[0].is_primary_key is True
    assert cols[0].is_identity is True

    page = repo.query_rows("dbo", "Patients", cols, search="Ali", sort_col="INVALID_COL", sort_dir="DESC")
    assert page.total == 1
    assert page.rows == [{"Id": 10, "FullName": "Ali Rezaei", "IsActive": 1}]
    # Verify fallback sort column was whitelisted to 'Id'
    last_data_sql = connections[-1].queries[-1][0]
    assert "ORDER BY [Id] DESC" in last_data_sql

    rec = repo.get_record("dbo", "Patients", cols, "Id", 10)
    assert rec == {"Id": 10, "FullName": "Ali Rezaei", "IsActive": 1}

    assert repo.insert_record("dbo", "Patients", cols, {"FullName": "Sara", "IsActive": 1}) == 1
    assert connections[-1].committed is True

    assert repo.update_record("dbo", "Patients", cols, "Id", 10, {"FullName": "Ali M", "IsActive": 0}) == 1
    assert repo.delete_record("dbo", "Patients", "Id", 10) == 1
