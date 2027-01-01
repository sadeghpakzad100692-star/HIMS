"""Modal dialog for inserting or updating a record in a SQL Server base table."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any, Callable

from ..db import DatabaseError, SqlServerRepository, coerce_column_value
from ..models import ColumnMeta
from .icon_utils import apply_window_icon


class RecordEditorDialog(tk.Toplevel):
    """Dynamic form dialog for creating or editing a SQL Server table row."""

    def __init__(
        self,
        parent: tk.Misc,
        repo: SqlServerRepository,
        schema_name: str,
        table_name: str,
        columns: list[ColumnMeta],
        pk_col: str,
        existing_record: dict[str, Any] | None = None,
        on_saved: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.schema_name = schema_name
        self.table_name = table_name
        self.columns = columns
        self.pk_col = pk_col
        self.existing_record = existing_record
        self.is_edit = existing_record is not None
        self.on_saved = on_saved

        action_label = "ویرایش رکورد" if self.is_edit else "افزودن رکورد جدید"
        self.title(f"{action_label} — [{schema_name}].[{table_name}]")
        self.geometry("620x540")
        self.minsize(500, 400)
        apply_window_icon(self)
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        self.field_widgets: dict[str, tuple[ColumnMeta, Any]] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        container = ttk.Frame(self, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        header_text = (
            f"ویرایش اطلاعات جدول [{self.schema_name}].[{self.table_name}]"
            if self.is_edit
            else f"ثبت رکورد جدید در جدول [{self.schema_name}].[{self.table_name}]"
        )
        ttk.Label(container, text=header_text, font=("Tahoma", 10, "bold")).pack(
            anchor=tk.W, pady=(0, 8)
        )

        # Scrollable form area
        canvas = tk.Canvas(container, highlightthickness=0)
        scrollbar = ttk.Scrollbar(container, orient=tk.VERTICAL, command=canvas.yview)
        form_frame = ttk.Frame(canvas, padding=4)

        form_frame.bind(
            "<Configure>",
            lambda _e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas_window = canvas.create_window((0, 0), window=form_frame, anchor=tk.NW)
        canvas.bind(
            "<Configure>",
            lambda e: canvas.itemconfigure(canvas_window, width=e.width),
        )
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        row_idx = 0
        for col in self.columns:
            is_pk_locked = self.is_edit and col.name == self.pk_col
            if col.is_identity and not self.is_edit:
                continue

            req_mark = " *" if (not col.nullable and not col.is_identity and col.default_value is None) else ""
            label_text = f"{col.name} ({col.normalized_type}){req_mark}:"
            ttk.Label(form_frame, text=label_text).grid(
                row=row_idx, column=0, sticky=tk.NW, padx=(4, 10), pady=5
            )

            initial_val = self.existing_record.get(col.name, "") if self.existing_record else ""

            if col.is_identity or is_pk_locked:
                var = tk.StringVar(value=str(initial_val))
                entry = ttk.Entry(form_frame, textvariable=var, state="readonly")
                entry.grid(row=row_idx, column=1, sticky=tk.EW, pady=5)
            elif col.is_boolean:
                checked = str(initial_val).strip().lower() in {"1", "true", "yes"}
                var = tk.BooleanVar(value=checked)
                chk = ttk.Checkbutton(form_frame, text="فعال / بله", variable=var)
                chk.grid(row=row_idx, column=1, sticky=tk.W, pady=5)
                self.field_widgets[col.name] = (col, var)
            elif col.normalized_type in {"TEXT", "NTEXT", "XML"} or col.max_length == -1 or (
                col.max_length is not None and col.max_length > 255
            ):
                txt = ScrolledText(form_frame, height=4, width=40, font=("Tahoma", 9))
                txt.insert("1.0", "" if initial_val is None else str(initial_val))
                txt.grid(row=row_idx, column=1, sticky=tk.EW, pady=5)
                self.field_widgets[col.name] = (col, txt)
            else:
                var = tk.StringVar(value="" if initial_val is None else str(initial_val))
                entry = ttk.Entry(form_frame, textvariable=var)
                entry.grid(row=row_idx, column=1, sticky=tk.EW, pady=5)
                self.field_widgets[col.name] = (col, var)

            row_idx += 1

        form_frame.columnconfigure(1, weight=1)

        btn_bar = ttk.Frame(self, padding=(12, 6, 12, 12))
        btn_bar.pack(fill=tk.X)
        ttk.Button(btn_bar, text="ذخیره تغییرات", command=self._on_save).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btn_bar, text="انصراف", command=self.destroy).pack(side=tk.LEFT)

    def _collect_values(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for col_name, (col, widget) in self.field_widgets.items():
            if isinstance(widget, ScrolledText):
                raw = widget.get("1.0", "end-1c")
            else:
                raw = widget.get()
            payload[col_name] = coerce_column_value(col, raw)
        return payload

    def _on_save(self) -> None:
        try:
            values = self._collect_values()
            if self.is_edit and self.existing_record is not None:
                pk_val = self.existing_record[self.pk_col]
                self.repo.update_record(
                    self.schema_name,
                    self.table_name,
                    self.columns,
                    self.pk_col,
                    pk_val,
                    values,
                )
                messagebox.showinfo("موفق", "رکورد با موفقیت بروزرسانی شد.", parent=self)
            else:
                self.repo.insert_record(
                    self.schema_name,
                    self.table_name,
                    self.columns,
                    values,
                )
                messagebox.showinfo("موفق", "رکورد جدید با موفقیت ثبت شد.", parent=self)

            if self.on_saved:
                self.on_saved()
            self.destroy()
        except ValueError as exc:
            messagebox.showwarning("خطای اعتبارسنجی", str(exc), parent=self)
        except DatabaseError as exc:
            messagebox.showerror("خطای SQL Server", str(exc), parent=self)
        except Exception as exc:
            messagebox.showerror("خطا", str(exc), parent=self)
