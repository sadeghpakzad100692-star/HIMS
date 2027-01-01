"""Headless Tkinter UI smoke tests for HIMS main, CRUD, View, and Edit windows."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("tkinter")

from hims.models import ConnectionProfile
from hims.ui.crud_window import TableCrudWindow
from hims.ui.dialogs import RecordEditorDialog
from hims.ui.main_window import HimsMainWindow
from hims.ui.view_window import ViewGridWindow


class InMemorySqlServerMock:
    """In-memory fake SQL Server backing tables + a view over the base table."""

    def __init__(self) -> None:
        self.patients: dict[int, dict[str, Any]] = {
            1: {"Id": 1, "FullName": "زهرا کریمی", "Age": 32, "IsActive": 1},
            2: {"Id": 2, "FullName": "حسین احمدی", "Age": 45, "IsActive": 1},
        }
        self.next_id = 3

    def connector(self, _profile: ConnectionProfile) -> Any:
        db = self

        class Cursor:
            def __init__(self) -> None:
                self._rows: list[tuple[Any, ...]] = []
                self.rowcount = 0

            def execute(self, sql: str, params: list[Any] | tuple[Any, ...] = ()) -> Cursor:
                p = list(params)
                u = " ".join(sql.split()).upper()

                if "SELECT @@VERSION" in u:
                    self._rows = [("Microsoft SQL Server 2022",)]
                elif "FROM INFORMATION_SCHEMA.TABLES" in u:
                    self._rows = [("dbo", "Patients")]
                elif "FROM INFORMATION_SCHEMA.VIEWS" in u:
                    self._rows = [("dbo", "vw_Patients")]
                elif "FROM INFORMATION_SCHEMA.VIEW_TABLE_USAGE" in u:
                    self._rows = [("dbo", "Patients")]
                elif "FROM INFORMATION_SCHEMA.COLUMNS" in u:
                    obj = p[1]
                    if obj == "Patients":
                        self._rows = [
                            ("Id", "int", None, 10, 0, "NO", None, 1, 1),
                            ("FullName", "nvarchar", 100, None, None, "NO", None, 0, 0),
                            ("Age", "int", None, 10, 0, "NO", None, 0, 0),
                            ("IsActive", "bit", None, None, None, "NO", None, 0, 0),
                        ]
                    else:
                        self._rows = [
                            ("Id", "int", None, 10, 0, "NO", None, 0, 0),
                            ("FullName", "nvarchar", 100, None, None, "NO", None, 0, 0),
                            ("IsActive", "bit", None, None, None, "NO", None, 0, 0),
                        ]
                elif u.startswith("INSERT INTO [DBO].[PATIENTS]"):
                    nid = db.next_id
                    db.next_id += 1
                    db.patients[nid] = {
                        "Id": nid,
                        "FullName": p[0],
                        "Age": p[1],
                        "IsActive": p[2],
                    }
                    self.rowcount = 1
                elif u.startswith("UPDATE [DBO].[PATIENTS]"):
                    pk_val = int(p[-1])
                    if pk_val in db.patients:
                        db.patients[pk_val]["FullName"] = p[0]
                        db.patients[pk_val]["Age"] = p[1]
                        db.patients[pk_val]["IsActive"] = p[2]
                        self.rowcount = 1
                elif u.startswith("DELETE FROM [DBO].[PATIENTS]"):
                    pk_val = int(p[0])
                    self.rowcount = 1 if db.patients.pop(pk_val, None) else 0
                elif u.startswith("SELECT COUNT(*)"):
                    self._rows = [(len(db.patients),)]
                elif "FROM [DBO].[VW_PATIENTS]" in u:
                    self._rows = [
                        (r["Id"], r["FullName"], r["IsActive"])
                        for r in db.patients.values()
                    ]
                elif "FROM [DBO].[PATIENTS]" in u and "WHERE [ID] = ?" in u:
                    rec = db.patients.get(int(p[0]))
                    self._rows = (
                        [(rec["Id"], rec["FullName"], rec["Age"], rec["IsActive"])]
                        if rec
                        else []
                    )
                elif "FROM [DBO].[PATIENTS]" in u:
                    self._rows = [
                        (r["Id"], r["FullName"], r["Age"], r["IsActive"])
                        for r in db.patients.values()
                    ]
                return self

            def fetchall(self) -> list[tuple[Any, ...]]:
                return list(self._rows)

            def fetchone(self) -> tuple[Any, ...] | None:
                return self._rows[0] if self._rows else None

        class Conn:
            def __enter__(self) -> Conn:
                return self

            def __exit__(self, *_args: Any) -> None:
                return None

            def cursor(self) -> Cursor:
                return Cursor()

            def commit(self) -> None:
                return None

        return Conn()


def test_hims_gui_admin_crud_and_view_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name != "nt" and not os.environ.get("DISPLAY"):
        pytest.skip("No DISPLAY available for Tkinter UI smoke test")

    from tkinter import messagebox

    monkeypatch.setattr(messagebox, "showinfo", lambda *_a, **_kw: "ok")
    monkeypatch.setattr(messagebox, "askyesno", lambda *_a, **_kw: True)

    mock_db = InMemorySqlServerMock()
    ws_path = tmp_path / "workspace.json"
    app = HimsMainWindow(workspace_path=ws_path, connector=mock_db.connector)
    try:
        app.update()
        # 1. Admin connects and discovers tables + views
        app._connect_and_discover()
        assert app.discovered_tables == [("dbo", "Patients")]
        assert app.discovered_views == [("dbo", "vw_Patients")]

        # 2. Register table & open TableCrudWindow
        app._register_table(open_immediately=False)
        assert len(app.workspace.managed_tables) == 1
        app.tables_tree.selection_set("0")
        app._open_selected_managed_table()
        app.update()

        crud_wins = [w for w in app.winfo_children() if isinstance(w, TableCrudWindow)]
        assert len(crud_wins) == 1
        assert len(crud_wins[0].current_rows) == 2

        # 3. Register view (auto-mapped to dbo.Patients) & open ViewGridWindow
        app._register_view(open_immediately=False)
        assert len(app.workspace.managed_views) == 1
        assert app.workspace.managed_views[0].base_table == "Patients"

        app.views_tree.selection_set("0")
        app._open_selected_managed_view()
        app.update()

        view_wins = [w for w in app.winfo_children() if isinstance(w, ViewGridWindow)]
        assert len(view_wins) == 1
        vw = view_wins[0]
        assert len(vw.current_rows) == 2

        # 4. Select row 0 in View and open Base Table Edit Dialog
        vw.tree.selection_set("0")
        vw._edit_base_table_record()
        vw.update()
        edit_dlgs = [w for w in vw.winfo_children() if isinstance(w, RecordEditorDialog)]
        assert len(edit_dlgs) == 1
        dlg = edit_dlgs[0]
        # Modify FullName in Base Table dialog and save
        _, name_var = dlg.field_widgets["FullName"]
        name_var.set("زهرا کریمی ویرایش‌شده")
        dlg._on_save()
        vw.update()
        assert mock_db.patients[1]["FullName"] == "زهرا کریمی ویرایش‌شده"
        assert vw.current_rows[0]["FullName"] == "زهرا کریمی ویرایش‌شده"

        # 5. Open separate Base Table window from ViewGridWindow
        vw._open_separate_base_table_window()
        vw.update()
        sep_crud_wins = [w for w in vw.winfo_children() if isinstance(w, TableCrudWindow)]
        assert len(sep_crud_wins) == 1

        # 6. Delete row 2 from Base Table via ViewGridWindow
        vw.tree.selection_set("1")
        vw._delete_base_table_record()
        vw.update()
        assert 2 not in mock_db.patients
        assert len(vw.current_rows) == 1
    finally:
        app.destroy()
