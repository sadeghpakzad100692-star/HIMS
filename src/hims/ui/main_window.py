"""Main desktop window for HIMS: Admin SQL Server configuration, Table CRUD launcher, and View manager."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable

from .. import __version__
from ..db import DatabaseError, SqlServerRepository
from ..models import (
    ConnectionProfile,
    HimsWorkspace,
    ManagedTableConfig,
    ManagedViewConfig,
    load_workspace,
    save_workspace,
)
from .crud_window import TableCrudWindow
from .icon_utils import apply_window_icon
from .view_window import ViewGridWindow


class HimsMainWindow(tk.Tk):
    """Main window of HIMS combining the User Workspace and Admin Management sections."""

    def __init__(
        self,
        workspace_path: str | Path | None = None,
        connector: Callable[[ConnectionProfile], object] | None = None,
    ) -> None:
        super().__init__()
        self.workspace_path = Path(workspace_path) if workspace_path else None
        self.connector = connector
        self.workspace: HimsWorkspace = load_workspace(self.workspace_path)

        self.discovered_tables: list[tuple[str, str]] = []
        self.discovered_views: list[tuple[str, str]] = []

        self.title(f"HIMS v{__version__} — رابط دسکتاپ مدیریت و کار با SQL Server")
        self.geometry("1080x760")
        self.minsize(900, 640)
        apply_window_icon(self, default=True)

        self._setup_styles()
        self._init_vars()
        self._build_ui()
        self._refresh_workspace_lists()

    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Title.TLabel", font=("Tahoma", 12, "bold"))
        style.configure("Section.TLabel", font=("Tahoma", 10, "bold"))
        style.configure("Primary.TButton", font=("Tahoma", 9, "bold"), padding=5)

    def _init_vars(self) -> None:
        c = self.workspace.connection
        self.server_var = tk.StringVar(value=c.server)
        self.port_var = tk.StringVar(value=str(c.port) if c.port else "")
        self.database_var = tk.StringVar(value=c.database)
        self.user_var = tk.StringVar(value=c.username)
        self.password_var = tk.StringVar(value=c.password)
        self.trusted_var = tk.BooleanVar(value=c.trusted_connection)
        self.trust_cert_var = tk.BooleanVar(value=c.trust_server_certificate)

        # Admin: Table registration vars
        self.admin_table_var = tk.StringVar(value="")
        self.admin_table_pk_var = tk.StringVar(value="")
        self.admin_table_label_var = tk.StringVar(value="")

        # Admin: View registration vars
        self.admin_view_var = tk.StringVar(value="")
        self.admin_view_key_var = tk.StringVar(value="")
        self.admin_view_base_table_var = tk.StringVar(value="")
        self.admin_view_base_pk_var = tk.StringVar(value="")
        self.admin_view_label_var = tk.StringVar(value="")

        self.status_var = tk.StringVar(
            value="آماده. از تب «بخش مدیریت» به SQL Server متصل شوید یا جداول/ویوهای ثبت‌شده را باز کنید."
        )

    def _current_profile(self) -> ConnectionProfile:
        port_txt = self.port_var.get().strip()
        port = int(port_txt) if port_txt.isdigit() else None
        return ConnectionProfile(
            name=self.workspace.connection.name,
            server=self.server_var.get().strip(),
            port=port,
            database=self.database_var.get().strip(),
            username=self.user_var.get().strip(),
            password=self.password_var.get(),
            trusted_connection=self.trusted_var.get(),
            trust_server_certificate=self.trust_cert_var.get(),
            driver=self.workspace.connection.driver,
        )

    def _repo(self) -> SqlServerRepository:
        profile = self._current_profile()
        self.workspace.connection = profile
        return SqlServerRepository(profile, connector=self.connector)

    def _build_ui(self) -> None:
        root_frame = ttk.Frame(self, padding=12)
        root_frame.pack(fill=tk.BOTH, expand=True)

        # Top Title Bar
        header = ttk.Frame(root_frame)
        header.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            header,
            text="HIMS — سیستم مدیریت جداول و ویوهای SQL Server",
            style="Title.TLabel",
        ).pack(side=tk.LEFT)
        ttk.Button(
            header,
            text="ذخیره پیکربندی Workspace",
            command=self._save_current_workspace,
        ).pack(side=tk.RIGHT)

        # Main Tabs
        self.notebook = ttk.Notebook(root_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self._build_workspace_tab()
        self._build_admin_tab()

        # Status Bar
        status_bar = ttk.Frame(root_frame, padding=(2, 6, 2, 0))
        status_bar.pack(fill=tk.X)
        ttk.Label(status_bar, textvariable=self.status_var).pack(side=tk.LEFT)

    def _build_workspace_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="میز کار (باز کردن پنجره‌های CRUD و ویوها)")

        paned = ttk.PanedWindow(tab, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True)

        # Left Panel: Registered Tables for CRUD
        tbl_frame = ttk.LabelFrame(paned, text="جداول معرفی‌شده (عملیات کامل CRUD)", padding=8)
        paned.add(tbl_frame, weight=1)

        self.tables_tree = ttk.Treeview(
            tbl_frame,
            columns=("label", "table", "pk"),
            show="headings",
            selectmode="browse",
        )
        self.tables_tree.heading("label", text="عنوان")
        self.tables_tree.heading("table", text="نام جدول")
        self.tables_tree.heading("pk", text="کلید اصلی")
        self.tables_tree.column("label", width=150)
        self.tables_tree.column("table", width=160)
        self.tables_tree.column("pk", width=90)
        self.tables_tree.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        self.tables_tree.bind("<Double-1>", lambda _e: self._open_selected_managed_table())

        tbl_btns = ttk.Frame(tbl_frame)
        tbl_btns.pack(fill=tk.X)
        ttk.Button(
            tbl_btns,
            text="باز کردن پنجره CRUD",
            style="Primary.TButton",
            command=self._open_selected_managed_table,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            tbl_btns,
            text="حذف از لیست",
            command=self._remove_selected_managed_table,
        ).pack(side=tk.LEFT)

        # Right Panel: Registered Views linked to Base Tables
        view_frame = ttk.LabelFrame(
            paned,
            text="ویوهای معرفی‌شده (جدول ویو + ویرایش/حذف جدول اصلی)",
            padding=8,
        )
        paned.add(view_frame, weight=1)

        self.views_tree = ttk.Treeview(
            view_frame,
            columns=("label", "view", "base", "keys"),
            show="headings",
            selectmode="browse",
        )
        self.views_tree.heading("label", text="عنوان")
        self.views_tree.heading("view", text="نام ویو")
        self.views_tree.heading("base", text="جدول اصلی")
        self.views_tree.heading("keys", text="نگاشت کلید")
        self.views_tree.column("label", width=120)
        self.views_tree.column("view", width=140)
        self.views_tree.column("base", width=140)
        self.views_tree.column("keys", width=110)
        self.views_tree.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        self.views_tree.bind("<Double-1>", lambda _e: self._open_selected_managed_view())

        view_btns = ttk.Frame(view_frame)
        view_btns.pack(fill=tk.X)
        ttk.Button(
            view_btns,
            text="باز کردن محیط جدول ویو",
            style="Primary.TButton",
            command=self._open_selected_managed_view,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            view_btns,
            text="باز کردن جدول اصلی",
            command=self._open_base_table_of_selected_view,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            view_btns,
            text="حذف از لیست",
            command=self._remove_selected_managed_view,
        ).pack(side=tk.LEFT)

    def _build_admin_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="بخش مدیریت (اتصال به SQL Server و معرفی جداول/ویوها)")

        # 1. SQL Server Connection Box
        conn_box = ttk.LabelFrame(tab, text="۱. اتصال مستقیم به SQL Server", padding=10)
        conn_box.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(conn_box, text="سرور (Host / Instance):").grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        ttk.Entry(conn_box, textvariable=self.server_var, width=22).grid(row=0, column=1, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(conn_box, text="پورت:").grid(row=0, column=2, sticky=tk.W, padx=4, pady=4)
        ttk.Entry(conn_box, textvariable=self.port_var, width=9).grid(row=0, column=3, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(conn_box, text="دیتابیس:").grid(row=0, column=4, sticky=tk.W, padx=4, pady=4)
        ttk.Entry(conn_box, textvariable=self.database_var, width=20).grid(row=0, column=5, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(conn_box, text="نام کاربری:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=4)
        ttk.Entry(conn_box, textvariable=self.user_var, width=22).grid(row=1, column=1, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(conn_box, text="رمز عبور:").grid(row=1, column=2, sticky=tk.W, padx=4, pady=4)
        ttk.Entry(conn_box, textvariable=self.password_var, width=16, show="*").grid(row=1, column=3, sticky=tk.EW, padx=4, pady=4)

        flags_frame = ttk.Frame(conn_box)
        flags_frame.grid(row=1, column=4, columnspan=2, sticky=tk.W, padx=4, pady=4)
        ttk.Checkbutton(flags_frame, text="Windows Auth", variable=self.trusted_var).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Checkbutton(flags_frame, text="TrustServerCertificate", variable=self.trust_cert_var).pack(side=tk.LEFT)

        ttk.Button(
            conn_box,
            text="اتصال و دریافت لیست جداول و ویوها",
            style="Primary.TButton",
            command=self._connect_and_discover,
        ).grid(row=2, column=0, columnspan=6, sticky=tk.W, padx=4, pady=(8, 2))

        for col_idx in (1, 3, 5):
            conn_box.columnconfigure(col_idx, weight=1)

        # 2. Configure CRUD Table
        table_box = ttk.LabelFrame(
            tab,
            text="۲. تعیین جدول اصلی برای عملیات CRUD",
            padding=10,
        )
        table_box.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(table_box, text="انتخاب جدول:").grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        self.admin_table_combo = ttk.Combobox(
            table_box, textvariable=self.admin_table_var, state="readonly", width=32
        )
        self.admin_table_combo.grid(row=0, column=1, sticky=tk.EW, padx=4, pady=4)
        self.admin_table_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_admin_table_selected())

        ttk.Label(table_box, text="ستون کلید اصلی (PK):").grid(row=0, column=2, sticky=tk.W, padx=4, pady=4)
        self.admin_table_pk_combo = ttk.Combobox(
            table_box, textvariable=self.admin_table_pk_var, state="readonly", width=22
        )
        self.admin_table_pk_combo.grid(row=0, column=3, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(table_box, text="عنوان نمایشی:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=4)
        ttk.Entry(table_box, textvariable=self.admin_table_label_var, width=32).grid(
            row=1, column=1, sticky=tk.EW, padx=4, pady=4
        )

        tbl_action_row = ttk.Frame(table_box)
        tbl_action_row.grid(row=1, column=2, columnspan=2, sticky=tk.E, padx=4, pady=4)
        ttk.Button(
            tbl_action_row,
            text="ثبت جدول در لیست CRUD",
            command=lambda: self._register_table(open_immediately=False),
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            tbl_action_row,
            text="ثبت و باز کردن پنجره CRUD",
            style="Primary.TButton",
            command=lambda: self._register_table(open_immediately=True),
        ).pack(side=tk.LEFT)

        table_box.columnconfigure(1, weight=1)
        table_box.columnconfigure(3, weight=1)

        # 3. Configure SQL Server View -> Base Table Mapping
        view_box = ttk.LabelFrame(
            tab,
            text="۳. معرفی مستقیم Viewهای SQL Server و اتصال به جدول اصلی",
            padding=10,
        )
        view_box.pack(fill=tk.X)

        ttk.Label(view_box, text="انتخاب View:").grid(row=0, column=0, sticky=tk.W, padx=4, pady=4)
        self.admin_view_combo = ttk.Combobox(
            view_box, textvariable=self.admin_view_var, state="readonly", width=30
        )
        self.admin_view_combo.grid(row=0, column=1, sticky=tk.EW, padx=4, pady=4)
        self.admin_view_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_admin_view_selected())

        ttk.Label(view_box, text="ستون کلید در View:").grid(row=0, column=2, sticky=tk.W, padx=4, pady=4)
        self.admin_view_key_combo = ttk.Combobox(
            view_box, textvariable=self.admin_view_key_var, state="readonly", width=22
        )
        self.admin_view_key_combo.grid(row=0, column=3, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(view_box, text="جدول اصلی متناظر:").grid(row=1, column=0, sticky=tk.W, padx=4, pady=4)
        self.admin_view_base_combo = ttk.Combobox(
            view_box, textvariable=self.admin_view_base_table_var, state="readonly", width=30
        )
        self.admin_view_base_combo.grid(row=1, column=1, sticky=tk.EW, padx=4, pady=4)
        self.admin_view_base_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_admin_view_base_selected())

        ttk.Label(view_box, text="ستون PK در جدول اصلی:").grid(row=1, column=2, sticky=tk.W, padx=4, pady=4)
        self.admin_view_base_pk_combo = ttk.Combobox(
            view_box, textvariable=self.admin_view_base_pk_var, state="readonly", width=22
        )
        self.admin_view_base_pk_combo.grid(row=1, column=3, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(view_box, text="عنوان نمایشی View:").grid(row=2, column=0, sticky=tk.W, padx=4, pady=4)
        ttk.Entry(view_box, textvariable=self.admin_view_label_var, width=30).grid(
            row=2, column=1, sticky=tk.EW, padx=4, pady=4
        )

        view_action_row = ttk.Frame(view_box)
        view_action_row.grid(row=2, column=2, columnspan=2, sticky=tk.E, padx=4, pady=4)
        ttk.Button(
            view_action_row,
            text="ثبت View در HIMS",
            command=lambda: self._register_view(open_immediately=False),
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            view_action_row,
            text="ثبت و باز کردن محیط جدول View",
            style="Primary.TButton",
            command=lambda: self._register_view(open_immediately=True),
        ).pack(side=tk.LEFT)

        view_box.columnconfigure(1, weight=1)
        view_box.columnconfigure(3, weight=1)

    def _refresh_workspace_lists(self) -> None:
        for item in self.tables_tree.get_children():
            self.tables_tree.delete(item)
        for idx, t in enumerate(self.workspace.managed_tables):
            self.tables_tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(t.label, t.full_name, t.primary_key_column or "Auto"),
            )

        for item in self.views_tree.get_children():
            self.views_tree.delete(item)
        for idx, v in enumerate(self.workspace.managed_views):
            self.views_tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(
                    v.label,
                    v.full_view_name,
                    v.full_base_name,
                    f"{v.view_key_column} → {v.base_pk_column}",
                ),
            )

    def _save_current_workspace(self) -> None:
        self.workspace.connection = self._current_profile()
        saved_path = save_workspace(self.workspace, self.workspace_path)
        self.status_var.set(f"تنظیمات در {saved_path} ذخیره شد.")

    def _connect_and_discover(self) -> None:
        try:
            repo = self._repo()
            version = repo.test_connection()
            self.discovered_tables = repo.list_tables()
            self.discovered_views = repo.list_views()

            table_names = [f"{s}.{t}" for s, t in self.discovered_tables]
            view_names = [f"{s}.{v}" for s, v in self.discovered_views]

            self.admin_table_combo["values"] = table_names
            self.admin_view_base_combo["values"] = table_names
            self.admin_view_combo["values"] = view_names

            if table_names:
                self.admin_table_var.set(table_names[0])
                self._on_admin_table_selected()
            if view_names:
                self.admin_view_var.set(view_names[0])
                self._on_admin_view_selected()

            self._save_current_workspace()
            self.status_var.set(
                f"متصل شد ({version[:55]}...) | {len(table_names)} جدول و {len(view_names)} ویو یافت شد."
            )
            messagebox.showinfo(
                "اتصال موفق",
                f"اتصال به SQL Server برقرار شد.\nتعداد جداول: {len(table_names)}\nتعداد ویوها: {len(view_names)}",
                parent=self,
            )
        except DatabaseError as exc:
            messagebox.showerror("خطای اتصال به SQL Server", str(exc), parent=self)

    def _on_admin_table_selected(self) -> None:
        chosen = self.admin_table_var.get().strip()
        if "." not in chosen:
            return
        schema_name, table_name = chosen.split(".", 1)
        try:
            cols = self._repo().get_columns(schema_name, table_name)
            col_names = [c.name for c in cols]
            self.admin_table_pk_combo["values"] = col_names
            pk = next((c.name for c in cols if c.is_primary_key), None) or next(
                (c.name for c in cols if c.is_identity), col_names[0]
            )
            self.admin_table_pk_var.set(pk)
            if not self.admin_table_label_var.get().strip():
                self.admin_table_label_var.set(table_name)
            else:
                self.admin_table_label_var.set(table_name)
        except DatabaseError as exc:
            messagebox.showerror("خطا در خواندن ستون‌های جدول", str(exc), parent=self)

    def _on_admin_view_selected(self) -> None:
        chosen = self.admin_view_var.get().strip()
        if "." not in chosen:
            return
        view_schema, view_name = chosen.split(".", 1)
        try:
            repo = self._repo()
            view_cols = repo.get_columns(view_schema, view_name)
            view_col_names = [c.name for c in view_cols]
            self.admin_view_key_combo["values"] = view_col_names
            if view_col_names:
                self.admin_view_key_var.set(view_col_names[0])
            self.admin_view_label_var.set(view_name)

            # Auto-suggest underlying base table
            suggested = repo.suggest_view_base_tables(view_schema, view_name)
            if suggested:
                base_str = f"{suggested[0][0]}.{suggested[0][1]}"
                self.admin_view_base_table_var.set(base_str)
                self._on_admin_view_base_selected()
        except DatabaseError as exc:
            messagebox.showerror("خطا در خواندن ویو", str(exc), parent=self)

    def _on_admin_view_base_selected(self) -> None:
        chosen = self.admin_view_base_table_var.get().strip()
        if "." not in chosen:
            return
        base_schema, base_table = chosen.split(".", 1)
        try:
            base_cols = self._repo().get_columns(base_schema, base_table)
            base_col_names = [c.name for c in base_cols]
            self.admin_view_base_pk_combo["values"] = base_col_names
            pk = next((c.name for c in base_cols if c.is_primary_key), None) or next(
                (c.name for c in base_cols if c.is_identity), base_col_names[0]
            )
            self.admin_view_base_pk_var.set(pk)

            # If view has a matching column name for pk, select it automatically
            view_cols = list(self.admin_view_key_combo["values"])
            if pk in view_cols:
                self.admin_view_key_var.set(pk)
        except DatabaseError as exc:
            messagebox.showerror("خطا در خواندن جدول اصلی ویو", str(exc), parent=self)

    def _register_table(self, open_immediately: bool = False) -> None:
        chosen = self.admin_table_var.get().strip()
        if "." not in chosen:
            messagebox.showwarning("هشدار", "ابتدا به SQL Server متصل شده و یک جدول انتخاب کنید.", parent=self)
            return
        schema_name, table_name = chosen.split(".", 1)
        cfg = ManagedTableConfig(
            schema_name=schema_name,
            table_name=table_name,
            display_name=self.admin_table_label_var.get().strip() or table_name,
            primary_key_column=self.admin_table_pk_var.get().strip(),
        )
        # Upsert into managed_tables
        self.workspace.managed_tables = [
            t for t in self.workspace.managed_tables if t.full_name != cfg.full_name
        ]
        self.workspace.managed_tables.append(cfg)
        self._refresh_workspace_lists()
        self._save_current_workspace()
        self.status_var.set(f"جدول {cfg.full_name} برای عملیات CRUD ثبت شد.")

        if open_immediately:
            TableCrudWindow(self, self._repo(), cfg)

    def _register_view(self, open_immediately: bool = False) -> None:
        chosen_view = self.admin_view_var.get().strip()
        chosen_base = self.admin_view_base_table_var.get().strip()
        view_key = self.admin_view_key_var.get().strip()
        base_pk = self.admin_view_base_pk_var.get().strip()

        if "." not in chosen_view or "." not in chosen_base or not view_key or not base_pk:
            messagebox.showwarning(
                "اطلاعات ناقص",
                "لطفاً ویو، جدول اصلی، ستون کلید ویو و ستون کلید اصلی جدول را کامل مشخص کنید.",
                parent=self,
            )
            return

        v_schema, v_name = chosen_view.split(".", 1)
        b_schema, b_table = chosen_base.split(".", 1)
        cfg = ManagedViewConfig(
            view_schema=v_schema,
            view_name=v_name,
            base_schema=b_schema,
            base_table=b_table,
            view_key_column=view_key,
            base_pk_column=base_pk,
            display_name=self.admin_view_label_var.get().strip() or v_name,
        )
        self.workspace.managed_views = [
            v for v in self.workspace.managed_views if v.full_view_name != cfg.full_view_name
        ]
        self.workspace.managed_views.append(cfg)
        self._refresh_workspace_lists()
        self._save_current_workspace()
        self.status_var.set(f"ویو {cfg.full_view_name} با اتصال به {cfg.full_base_name} ثبت شد.")

        if open_immediately:
            ViewGridWindow(self, self._repo(), cfg)

    def _open_selected_managed_table(self) -> None:
        sel = self.tables_tree.selection()
        if not sel:
            messagebox.showinfo("انتخاب جدول", "یک جدول را از لیست انتخاب کنید.", parent=self)
            return
        cfg = self.workspace.managed_tables[int(sel[0])]
        TableCrudWindow(self, self._repo(), cfg)

    def _remove_selected_managed_table(self) -> None:
        sel = self.tables_tree.selection()
        if not sel:
            return
        del self.workspace.managed_tables[int(sel[0])]
        self._refresh_workspace_lists()
        self._save_current_workspace()

    def _open_selected_managed_view(self) -> None:
        sel = self.views_tree.selection()
        if not sel:
            messagebox.showinfo("انتخاب ویو", "یک ویو را از لیست انتخاب کنید.", parent=self)
            return
        cfg = self.workspace.managed_views[int(sel[0])]
        ViewGridWindow(self, self._repo(), cfg)

    def _open_base_table_of_selected_view(self) -> None:
        sel = self.views_tree.selection()
        if not sel:
            messagebox.showinfo("انتخاب ویو", "یک ویو را از لیست انتخاب کنید.", parent=self)
            return
        v = self.workspace.managed_views[int(sel[0])]
        base_cfg = ManagedTableConfig(
            schema_name=v.base_schema,
            table_name=v.base_table,
            display_name=f"جدول اصلی ({v.full_base_name})",
            primary_key_column=v.base_pk_column,
        )
        TableCrudWindow(self, self._repo(), base_cfg)

    def _remove_selected_managed_view(self) -> None:
        sel = self.views_tree.selection()
        if not sel:
            return
        del self.workspace.managed_views[int(sel[0])]
        self._refresh_workspace_lists()
        self._save_current_workspace()


def launch_app() -> None:
    """Launch the HIMS Tkinter desktop application."""
    app = HimsMainWindow()
    app.mainloop()
