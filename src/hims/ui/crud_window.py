"""Full CRUD desktop window for a SQL Server base table."""

from __future__ import annotations

import csv
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from ..db import DatabaseError, SqlServerRepository
from ..models import ColumnMeta, ManagedTableConfig
from .dialogs import RecordEditorDialog
from .icon_utils import apply_window_icon


class TableCrudWindow(tk.Toplevel):
    """Interactive CRUD grid window (Select, Search, Sort, Paginate, Insert, Update, Delete)."""

    def __init__(
        self,
        parent: tk.Misc,
        repo: SqlServerRepository,
        table_cfg: ManagedTableConfig,
        initial_search: str = "",
        highlight_pk: Any = None,
        on_data_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.table_cfg = table_cfg
        self.on_data_changed = on_data_changed
        self.highlight_pk = highlight_pk

        self.columns: list[ColumnMeta] = []
        self.pk_col: str = table_cfg.primary_key_column
        self.current_rows: list[dict[str, Any]] = []

        self.page = 1
        self.per_page = 25
        self.total_pages = 1
        self.total_rows = 0
        self.sort_col: str | None = None
        self.sort_dir: str = "ASC"

        self.title(f"مدیریت CRUD جدول — {table_cfg.label} ({table_cfg.full_name})")
        self.geometry("1020x640")
        self.minsize(780, 500)
        apply_window_icon(self)

        self.search_var = tk.StringVar(value=initial_search)
        self.per_page_var = tk.IntVar(value=25)
        self.summary_var = tk.StringVar(value="در حال بارگذاری...")

        self._build_ui()
        self._load_schema_and_data()

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=10)
        outer.pack(fill=tk.BOTH, expand=True)

        # Header & CRUD Action Toolbar
        top_bar = ttk.Frame(outer)
        top_bar.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(
            top_bar,
            text=f"جدول: [{self.table_cfg.schema_name}].[{self.table_cfg.table_name}]",
            font=("Tahoma", 11, "bold"),
        ).pack(side=tk.LEFT)

        actions = ttk.Frame(top_bar)
        actions.pack(side=tk.RIGHT)
        ttk.Button(actions, text="+ افزودن رکورد", command=self._open_create).pack(side=tk.LEFT, padx=3)
        ttk.Button(actions, text="ویرایش انتخاب‌شده", command=self._open_edit_selected).pack(side=tk.LEFT, padx=3)
        ttk.Button(actions, text="حذف انتخاب‌شده", command=self._delete_selected).pack(side=tk.LEFT, padx=3)
        ttk.Button(actions, text="خروجی اکسل (CSV)", command=self._export_csv).pack(side=tk.LEFT, padx=3)
        ttk.Button(actions, text="بروزرسانی", command=self.refresh).pack(side=tk.LEFT, padx=3)

        # Filter & Page Size bar
        filter_bar = ttk.Frame(outer)
        filter_bar.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(filter_bar, text="جستجو:").pack(side=tk.LEFT, padx=(0, 4))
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

        self.tree.bind("<Double-1>", lambda _e: self._open_edit_selected())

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

    def _load_schema_and_data(self) -> None:
        try:
            self.columns = self.repo.get_columns(
                self.table_cfg.schema_name, self.table_cfg.table_name
            )
            if not self.pk_col:
                pk_candidates = [c.name for c in self.columns if c.is_primary_key]
                if not pk_candidates:
                    pk_candidates = [c.name for c in self.columns if c.is_identity]
                self.pk_col = pk_candidates[0] if pk_candidates else self.columns[0].name

            self.sort_col = self.pk_col
            col_names = [c.name for c in self.columns]
            self.tree["columns"] = col_names
            for col in self.columns:
                self.tree.heading(
                    col.name,
                    text=col.name,
                    command=lambda c=col.name: self._toggle_sort(c),
                )
                self.tree.column(col.name, width=130, minwidth=80, anchor=tk.W)

            self.refresh()
        except Exception as exc:
            messagebox.showerror("خطا در بارگذاری جدول", str(exc), parent=self)

    def refresh(self) -> None:
        if not self.columns:
            return
        try:
            res = self.repo.query_rows(
                self.table_cfg.schema_name,
                self.table_cfg.table_name,
                self.columns,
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

            target_iid: str | None = None
            col_names = [c.name for c in self.columns]
            for idx, row in enumerate(self.current_rows):
                vals = [row.get(c, "") for c in col_names]
                iid = str(idx)
                self.tree.insert("", tk.END, iid=iid, values=vals)
                if self.highlight_pk is not None and str(row.get(self.pk_col, "")) == str(self.highlight_pk):
                    target_iid = iid

            if target_iid is not None:
                self.tree.selection_set(target_iid)
                self.tree.see(target_iid)
                self.highlight_pk = None

            self.summary_var.set(
                f"صفحه {self.page} از {self.total_pages} | مجموع رکوردها: {self.total_rows} | کلید اصلی: {self.pk_col}"
            )
        except Exception as exc:
            messagebox.showerror("خطا در دریافت داده‌ها", str(exc), parent=self)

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

    def _notify_changed(self) -> None:
        self.refresh()
        if self.on_data_changed:
            self.on_data_changed()

    def _open_create(self) -> None:
        if not self.columns:
            return
        RecordEditorDialog(
            self,
            self.repo,
            self.table_cfg.schema_name,
            self.table_cfg.table_name,
            self.columns,
            self.pk_col,
            existing_record=None,
            on_saved=self._notify_changed,
        )

    def _open_edit_selected(self) -> None:
        row = self._selected_row()
        if row is None:
            messagebox.showinfo("انتخاب سطر", "لطفاً یک ردیف را از جدول انتخاب کنید.", parent=self)
            return
        pk_val = row.get(self.pk_col)
        try:
            fresh = self.repo.get_record(
                self.table_cfg.schema_name,
                self.table_cfg.table_name,
                self.columns,
                self.pk_col,
                pk_val,
            )
            if fresh is None:
                messagebox.showwarning("یافت نشد", "رکورد انتخاب‌شده دیگر در دیتابیس وجود ندارد.", parent=self)
                self.refresh()
                return
            RecordEditorDialog(
                self,
                self.repo,
                self.table_cfg.schema_name,
                self.table_cfg.table_name,
                self.columns,
                self.pk_col,
                existing_record=fresh,
                on_saved=self._notify_changed,
            )
        except Exception as exc:
            messagebox.showerror("خطا در واکشی رکورد", str(exc), parent=self)

    def _delete_selected(self) -> None:
        row = self._selected_row()
        if row is None:
            messagebox.showinfo("انتخاب سطر", "لطفاً یک ردیف را برای حذف انتخاب کنید.", parent=self)
            return
        pk_val = row.get(self.pk_col)
        confirm = messagebox.askyesno(
            "تایید حذف رکورد",
            f"آیا از حذف رکورد با {self.pk_col} = {pk_val} از جدول [{self.table_cfg.schema_name}].[{self.table_cfg.table_name}] اطمینان دارید؟",
            parent=self,
        )
        if not confirm:
            return
        try:
            self.repo.delete_record(
                self.table_cfg.schema_name,
                self.table_cfg.table_name,
                self.pk_col,
                pk_val,
            )
            self._notify_changed()
            messagebox.showinfo("حذف شد", "رکورد با موفقیت حذف گردید.", parent=self)
        except DatabaseError as exc:
            messagebox.showerror("خطا در حذف رکورد", str(exc), parent=self)

    def _export_csv(self) -> None:
        if not self.columns:
            return
        path = filedialog.asksaveasfilename(
            title="ذخیره خروجی اکسل (CSV)",
            defaultextension=".csv",
            initialfile=f"{self.table_cfg.table_name}.csv",
            filetypes=[("CSV (Excel UTF-8)", "*.csv")],
            parent=self,
        )
        if not path:
            return
        try:
            res = self.repo.query_rows(
                self.table_cfg.schema_name,
                self.table_cfg.table_name,
                self.columns,
                page=1,
                per_page=500,
                search=self.search_var.get(),
                sort_col=self.sort_col,
                sort_dir=self.sort_dir,
            )
            col_names = [c.name for c in self.columns]
            with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(col_names)
                for r in res.rows:
                    writer.writerow([r.get(c, "") for c in col_names])
            messagebox.showinfo("موفق", f"فایل خروجی در {path} ذخیره شد.", parent=self)
        except Exception as exc:
            messagebox.showerror("خطا در خروجی", str(exc), parent=self)
