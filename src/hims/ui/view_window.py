"""Desktop grid window for a SQL Server View linked to its underlying Base Table."""

from __future__ import annotations

import csv
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from ..db import DatabaseError, SqlServerRepository
from ..models import ColumnMeta, ManagedTableConfig, ManagedViewConfig
from .crud_window import TableCrudWindow
from .dialogs import RecordEditorDialog
from .icon_utils import apply_window_icon


class ViewGridWindow(tk.Toplevel):
    """Displays a SQL Server View in a table and allows Edit/Delete/Open Window on its Base Table."""

    def __init__(
        self,
        parent: tk.Misc,
        repo: SqlServerRepository,
        view_cfg: ManagedViewConfig,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.view_cfg = view_cfg

        self.view_columns: list[ColumnMeta] = []
        self.base_columns: list[ColumnMeta] = []
        self.current_rows: list[dict[str, Any]] = []

        self.page = 1
        self.per_page = 25
        self.total_pages = 1
        self.total_rows = 0
        self.sort_col: str | None = None
        self.sort_dir: str = "ASC"

        self.title(
            f"نمایش ویو — {view_cfg.label} (جدول اصلی: {view_cfg.full_base_name})"
        )
        self.geometry("1060x660")
        self.minsize(820, 520)
        apply_window_icon(self)

        self.search_var = tk.StringVar(value="")
        self.per_page_var = tk.IntVar(value=25)
        self.summary_var = tk.StringVar(value="در حال بارگذاری...")

        self._build_ui()
        self._load_metadata_and_data()

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=10)
        outer.pack(fill=tk.BOTH, expand=True)

        # Header & Base Table Action Toolbar
        top_bar = ttk.Frame(outer)
        top_bar.pack(fill=tk.X, pady=(0, 8))

        info_text = (
            f"ویو: [{self.view_cfg.view_schema}].[{self.view_cfg.view_name}]  |  "
            f"جدول اصلی: [{self.view_cfg.base_schema}].[{self.view_cfg.base_table}]  "
            f"({self.view_cfg.view_key_column} → {self.view_cfg.base_pk_column})"
        )
        ttk.Label(top_bar, text=info_text, font=("Tahoma", 10, "bold")).pack(side=tk.LEFT)

        actions = ttk.Frame(top_bar)
        actions.pack(side=tk.RIGHT)
        ttk.Button(
            actions,
            text="پنجره ویرایش جدول اصلی",
            command=self._edit_base_table_record,
        ).pack(side=tk.LEFT, padx=3)
        ttk.Button(
            actions,
            text="حذف ردیف از جدول اصلی",
            command=self._delete_base_table_record,
        ).pack(side=tk.LEFT, padx=3)
        ttk.Button(
            actions,
            text="باز کردن پنجره جداگانه جدول اصلی",
            command=self._open_separate_base_table_window,
        ).pack(side=tk.LEFT, padx=3)
        ttk.Button(actions, text="خروجی اکسل (CSV)", command=self._export_csv).pack(side=tk.LEFT, padx=3)
        ttk.Button(actions, text="بروزرسانی", command=self.refresh).pack(side=tk.LEFT, padx=3)

        # Filter & Page Size bar
        filter_bar = ttk.Frame(outer)
        filter_bar.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(filter_bar, text="جستجو در ویو:").pack(side=tk.LEFT, padx=(0, 4))
        search_entry = ttk.Entry(filter_bar, textvariable=self.search_var, width=36)
        search_entry.pack(side=tk.LEFT, padx=(0, 6))
        search_entry.bind("<Return>", lambda _e: self._apply_search())
        ttk.Button(filter_bar, text="بگرد", command=self._apply_search).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(filter_bar, text="پاک کردن", command=self._clear_search).pack(side=tk.LEFT)

        ttk.Label(filter_bar, text="تعداد ردیف در صفحه:").pack(side=tk.RIGHT, padx=(8, 4))
        per_page_combo = ttk.Combobox(
            filter_bar,
            textvariable=self.per_page_var,
            values=[10, 25, 50, 100, 200],
            state="readonly",
            width=6,
        )
        per_page_combo.pack(side=tk.RIGHT)
        per_page_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_per_page_changed())

        # Data Grid
        grid_frame = ttk.Frame(outer)
        grid_frame.pack(fill=tk.BOTH, expand=True)

        self.tree = ttk.Treeview(grid_frame, show="headings", selectmode="browse")
        y_scroll = ttk.Scrollbar(grid_frame, orient=tk.VERTICAL, command=self.tree.yview)
        x_scroll = ttk.Scrollbar(grid_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        y_scroll.grid(row=0, column=1, sticky=tk.NS)
        x_scroll.grid(row=1, column=0, sticky=tk.EW)
        grid_frame.rowconfigure(0, weight=1)
        grid_frame.columnconfigure(0, weight=1)

        # Double-click opens the base table record edit modal
        self.tree.bind("<Double-1>", lambda _e: self._edit_base_table_record())

        # Pagination Footer
        footer = ttk.Frame(outer)
        footer.pack(fill=tk.X, pady=(8, 0))
        ttk.Label(footer, textvariable=self.summary_var).pack(side=tk.LEFT)

        nav = ttk.Frame(footer)
        nav.pack(side=tk.RIGHT)
        ttk.Button(nav, text="« اول", width=6, command=lambda: self._go_page(1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(nav, text="‹ قبلی", width=7, command=lambda: self._go_page(self.page - 1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(nav, text="بعدی ›", width=7, command=lambda: self._go_page(self.page + 1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(nav, text="آخر »", width=6, command=lambda: self._go_page(self.total_pages)).pack(side=tk.LEFT, padx=2)

    def _load_metadata_and_data(self) -> None:
        try:
            self.view_columns = self.repo.get_columns(
                self.view_cfg.view_schema, self.view_cfg.view_name
            )
            self.base_columns = self.repo.get_columns(
                self.view_cfg.base_schema, self.view_cfg.base_table
            )

            view_col_names = [c.name for c in self.view_columns]
            self.sort_col = (
                self.view_cfg.view_key_column
                if self.view_cfg.view_key_column in view_col_names
                else view_col_names[0]
            )
            self.tree["columns"] = view_col_names
            for col in self.view_columns:
                self.tree.heading(
                    col.name,
                    text=col.name,
                    command=lambda c=col.name: self._toggle_sort(c),
                )
                self.tree.column(col.name, width=140, minwidth=80, anchor=tk.W)

            self.refresh()
        except Exception as exc:
            messagebox.showerror("خطا در بارگذاری ویو", str(exc), parent=self)

    def refresh(self) -> None:
        if not self.view_columns:
            return
        try:
            res = self.repo.query_rows(
                self.view_cfg.view_schema,
                self.view_cfg.view_name,
                self.view_columns,
                page=self.page,
                per_page=self.per_page,
                search=self.search_var.get(),
                sort_col=self.sort_col,
                sort_dir=self.sort_dir,
            )
            self.current_rows = res.rows
            self.total_rows = res.total
            self.page = res.page
            self.total_pages = res.total_pages

            for item in self.tree.get_children():
                self.tree.delete(item)

            col_names = [c.name for c in self.view_columns]
            for idx, row in enumerate(self.current_rows):
                vals = [row.get(c, "") for c in col_names]
                self.tree.insert("", tk.END, iid=str(idx), values=vals)

            self.summary_var.set(
                f"صفحه {self.page} از {self.total_pages} | مجموع رکوردهای ویو: {self.total_rows}"
            )
        except Exception as exc:
            messagebox.showerror("خطا در خواندن ویو", str(exc), parent=self)

    def _apply_search(self) -> None:
        self.page = 1
        self.refresh()

    def _clear_search(self) -> None:
        self.search_var.set("")
        self.page = 1
        self.refresh()

    def _on_per_page_changed(self) -> None:
        self.per_page = int(self.per_page_var.get() or 25)
        self.page = 1
        self.refresh()

    def _toggle_sort(self, col_name: str) -> None:
        if self.sort_col == col_name:
            self.sort_dir = "DESC" if self.sort_dir == "ASC" else "ASC"
        else:
            self.sort_col = col_name
            self.sort_dir = "ASC"
        self.page = 1
        self.refresh()

    def _go_page(self, target_page: int) -> None:
        bounded = max(1, min(self.total_pages, target_page))
        if bounded != self.page:
            self.page = bounded
            self.refresh()

    def _selected_row(self) -> dict[str, Any] | None:
        sel = self.tree.selection()
        if not sel:
            return None
        idx = int(sel[0])
        if 0 <= idx < len(self.current_rows):
            return self.current_rows[idx]
        return None

    def _edit_base_table_record(self) -> None:
        row = self._selected_row()
        if row is None:
            messagebox.showinfo(
                "انتخاب سطر",
                "لطفاً یک ردیف از ویو را انتخاب کنید تا رکورد متناظر در جدول اصلی ویرایش شود.",
                parent=self,
            )
            return

        key_val = row.get(self.view_cfg.view_key_column)
        if key_val in (None, ""):
            messagebox.showwarning(
                "کلید خالی",
                f"مقدار ستون کلید '{self.view_cfg.view_key_column}' در این سطر خالی است.",
                parent=self,
            )
            return

        try:
            base_record = self.repo.get_record(
                self.view_cfg.base_schema,
                self.view_cfg.base_table,
                self.base_columns,
                self.view_cfg.base_pk_column,
                key_val,
            )
            if base_record is None:
                messagebox.showwarning(
                    "یافت نشد",
                    f"رکورد متناظر ({self.view_cfg.base_pk_column} = {key_val}) در جدول اصلی پیدا نشد.",
                    parent=self,
                )
                return

            RecordEditorDialog(
                self,
                self.repo,
                self.view_cfg.base_schema,
                self.view_cfg.base_table,
                self.base_columns,
                self.view_cfg.base_pk_column,
                existing_record=base_record,
                on_saved=self.refresh,
            )
        except Exception as exc:
            messagebox.showerror("خطا در بارگذاری رکورد جدول اصلی", str(exc), parent=self)

    def _delete_base_table_record(self) -> None:
        row = self._selected_row()
        if row is None:
            messagebox.showinfo(
                "انتخاب سطر",
                "لطفاً یک ردیف از ویو را برای حذف از جدول اصلی انتخاب کنید.",
                parent=self,
            )
            return

        key_val = row.get(self.view_cfg.view_key_column)
        confirm = messagebox.askyesno(
            "تایید حذف از جدول اصلی",
            f"آیا از حذف ردیف با {self.view_cfg.base_pk_column} = {key_val} از جدول اصلی "
            f"[{self.view_cfg.base_schema}].[{self.view_cfg.base_table}] اطمینان دارید؟",
            parent=self,
        )
        if not confirm:
            return

        try:
            self.repo.delete_record(
                self.view_cfg.base_schema,
                self.view_cfg.base_table,
                self.view_cfg.base_pk_column,
                key_val,
            )
            self.refresh()
            messagebox.showinfo("حذف شد", "رکورد با موفقیت از جدول اصلی حذف گردید.", parent=self)
        except DatabaseError as exc:
            messagebox.showerror("خطا در حذف از جدول اصلی", str(exc), parent=self)

    def _open_separate_base_table_window(self) -> None:
        selected = self._selected_row()
        highlight_pk = selected.get(self.view_cfg.view_key_column) if selected else None
        base_cfg = ManagedTableConfig(
            schema_name=self.view_cfg.base_schema,
            table_name=self.view_cfg.base_table,
            display_name=f"جدول اصلی ({self.view_cfg.full_base_name})",
            primary_key_column=self.view_cfg.base_pk_column,
        )
        TableCrudWindow(
            self,
            self.repo,
            base_cfg,
            highlight_pk=highlight_pk,
            on_data_changed=self.refresh,
        )

    def _export_csv(self) -> None:
        if not self.view_columns:
            return
        path = filedialog.asksaveasfilename(
            title="ذخیره خروجی اکسل ویو (CSV)",
            defaultextension=".csv",
            initialfile=f"{self.view_cfg.view_name}.csv",
            filetypes=[("CSV (Excel UTF-8)", "*.csv")],
            parent=self,
        )
        if not path:
            return
        try:
            res = self.repo.query_rows(
                self.view_cfg.view_schema,
                self.view_cfg.view_name,
                self.view_columns,
                page=1,
                per_page=500,
                search=self.search_var.get(),
                sort_col=self.sort_col,
                sort_dir=self.sort_dir,
            )
            col_names = [c.name for c in self.view_columns]
            with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(col_names)
                for r in res.rows:
                    writer.writerow([r.get(c, "") for c in col_names])
            messagebox.showinfo("موفق", f"فایل خروجی ویو در {path} ذخیره شد.", parent=self)
        except Exception as exc:
            messagebox.showerror("خطا در خروجی", str(exc), parent=self)
