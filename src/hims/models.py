"""Data models and persistent JSON configuration for HIMS."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(slots=True)
class ConnectionProfile:
    """SQL Server connection settings."""

    name: str = "Default"
    server: str = "localhost"
    port: int | None = 1433
    database: str = "master"
    username: str = "sa"
    password: str = ""
    trusted_connection: bool = False
    trust_server_certificate: bool = True
    driver: str = ""

    def build_connection_string(self, detected_driver: str | None = None) -> str:
        driver_name = self.driver.strip() or (detected_driver or "ODBC Driver 18 for SQL Server")
        server_part = f"{self.server.strip()},{self.port}" if self.port else self.server.strip()
        parts = [
            f"DRIVER={{{driver_name}}}",
            f"SERVER={server_part}",
            f"DATABASE={self.database.strip()}",
        ]
        if self.trusted_connection:
            parts.append("Trusted_Connection=yes")
        else:
            parts.append(f"UID={self.username}")
            parts.append(f"PWD={self.password}")
        if self.trust_server_certificate:
            parts.append("TrustServerCertificate=yes")
        return ";".join(parts)


@dataclass(slots=True)
class ColumnMeta:
    """Metadata for a SQL Server table or view column."""

    name: str
    data_type: str
    max_length: int | None = None
    precision: int | None = None
    scale: int | None = None
    nullable: bool = True
    is_primary_key: bool = False
    is_identity: bool = False
    default_value: str | None = None

    @property
    def normalized_type(self) -> str:
        return self.data_type.strip().upper()

    @property
    def is_boolean(self) -> bool:
        return self.normalized_type == "BIT"

    @property
    def is_integer(self) -> bool:
        return self.normalized_type in {"INT", "BIGINT", "SMALLINT", "TINYINT"}

    @property
    def is_float(self) -> bool:
        return self.normalized_type in {"DECIMAL", "NUMERIC", "FLOAT", "REAL", "MONEY", "SMALLMONEY"}

    @property
    def is_editable(self) -> bool:
        return not self.is_identity


@dataclass(slots=True)
class ManagedTableConfig:
    """A SQL Server base table registered in HIMS Management for CRUD operations."""

    schema_name: str
    table_name: str
    display_name: str = ""
    primary_key_column: str = ""

    @property
    def full_name(self) -> str:
        return f"{self.schema_name}.{self.table_name}"

    @property
    def label(self) -> str:
        return self.display_name.strip() or self.full_name


@dataclass(slots=True)
class ManagedViewConfig:
    """A SQL Server view registered in HIMS and linked to its underlying base table."""

    view_schema: str
    view_name: str
    base_schema: str
    base_table: str
    view_key_column: str
    base_pk_column: str
    display_name: str = ""

    @property
    def full_view_name(self) -> str:
        return f"{self.view_schema}.{self.view_name}"

    @property
    def full_base_name(self) -> str:
        return f"{self.base_schema}.{self.base_table}"

    @property
    def label(self) -> str:
        return self.display_name.strip() or self.full_view_name


@dataclass(slots=True)
class HimsWorkspace:
    """Persistent HIMS workspace containing connection profile, managed tables, and views."""

    connection: ConnectionProfile = field(default_factory=ConnectionProfile)
    managed_tables: list[ManagedTableConfig] = field(default_factory=list)
    managed_views: list[ManagedViewConfig] = field(default_factory=list)


def default_workspace_path() -> Path:
    """Return default local workspace JSON path in user's home config directory."""
    return Path.home() / ".hims" / "workspace.json"


def save_workspace(workspace: HimsWorkspace, file_path: str | Path | None = None) -> Path:
    """Persist HIMS workspace configuration (excluding raw password by default unless needed)."""
    target = Path(file_path) if file_path else default_workspace_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn_dict = asdict(workspace.connection)
    payload = {
        "connection": conn_dict,
        "managed_tables": [asdict(t) for t in workspace.managed_tables],
        "managed_views": [asdict(v) for v in workspace.managed_views],
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def load_workspace(file_path: str | Path | None = None) -> HimsWorkspace:
    """Load HIMS workspace configuration if it exists, otherwise return an empty default."""
    target = Path(file_path) if file_path else default_workspace_path()
    if not target.is_file():
        return HimsWorkspace()
    raw = json.loads(target.read_text(encoding="utf-8"))
    conn_raw = raw.get("connection") or {}
    conn = ConnectionProfile(
        name=str(conn_raw.get("name", "Default")),
        server=str(conn_raw.get("server", "localhost")),
        port=int(conn_raw["port"]) if conn_raw.get("port") is not None else None,
        database=str(conn_raw.get("database", "master")),
        username=str(conn_raw.get("username", "sa")),
        password=str(conn_raw.get("password", "")),
        trusted_connection=bool(conn_raw.get("trusted_connection", False)),
        trust_server_certificate=bool(conn_raw.get("trust_server_certificate", True)),
        driver=str(conn_raw.get("driver", "")),
    )
    tables = [
        ManagedTableConfig(
            schema_name=str(t["schema_name"]),
            table_name=str(t["table_name"]),
            display_name=str(t.get("display_name", "")),
            primary_key_column=str(t.get("primary_key_column", "")),
        )
        for t in raw.get("managed_tables", [])
    ]
    views = [
        ManagedViewConfig(
            view_schema=str(v["view_schema"]),
            view_name=str(v["view_name"]),
            base_schema=str(v["base_schema"]),
            base_table=str(v["base_table"]),
            view_key_column=str(v["view_key_column"]),
            base_pk_column=str(v["base_pk_column"]),
            display_name=str(v.get("display_name", "")),
        )
        for v in raw.get("managed_views", [])
    ]
    return HimsWorkspace(connection=conn, managed_tables=tables, managed_views=views)
