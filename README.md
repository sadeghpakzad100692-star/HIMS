English | [فارسی](README.fa.md)

<p align="center">
  <img src="src/hims/assets/hims.png" alt="HIMS Icon" width="128" height="128">
</p>

# HIMS — SQL Server Desktop Manager, CRUD Client & View Editor

[![Build HIMS Executables & Run Tests](https://github.com/sadeghpakzad100692-star/HIMS/actions/workflows/build-executable.yml/badge.svg)](https://github.com/sadeghpakzad100692-star/HIMS/actions/workflows/build-executable.yml)

**HIMS** is a **Python 3.13** desktop application (Tkinter) for connecting directly to **Microsoft SQL Server**, managing tables with full **CRUD** operations, and working with **SQL Server Views** linked to their underlying base tables.

---

## Key Features

### 1. Administration & Direct SQL Server Connection
- Connect directly to Microsoft SQL Server via `pyodbc` (supports SQL Server Authentication, Windows Authentication / `Trusted_Connection`, custom ports, and `TrustServerCertificate`).
- Automatically discovers all **Base Tables** and **Views** in the target database.
- **Table Registration**: Pick any SQL Server table, review/set its primary key, assign a display title, and save it to your HIMS workspace (`~/.hims/workspace.json`).
- **View-to-Base-Table Registration**: Introduce SQL Server Views directly in HIMS. HIMS inspects `INFORMATION_SCHEMA.VIEW_TABLE_USAGE` to suggest the underlying base table automatically, and lets you map the View's key column to the Base Table's primary key (`view_key → base_pk`).

### 2. Full Table CRUD Window (`TableCrudWindow`)
- Opens a dedicated desktop data grid for any registered table:
  - **Create**: Dynamic form generated from SQL Server column metadata (`INT`, `DECIMAL`, `BIT`, `DATE`/`DATETIME`, `NVARCHAR`, `NVARCHAR(MAX)`, `IDENTITY` skip, required checks).
  - **Read / Search / Sort / Paginate**: Live multi-column search, clickable column sorting (`ASC`/`DESC`), configurable page size (`10 / 25 / 50 / 100 / 200`), and pagination controls.
  - **Update**: Double-click any row or click **Edit** to update the record directly in SQL Server.
  - **Delete**: Confirm and delete the selected row from SQL Server.
  - **Excel-ready CSV Export**: Export filtered/sorted rows as UTF-8 BOM `.csv`.

### 3. Interactive View Grid with Base Table Actions (`ViewGridWindow`)
- Opens a searchable, sortable, paginated table displaying a SQL Server **View**.
- From any selected row in the View, you can:
  1. **Open Base Table Edit Dialog**: Fetches the matching row from the underlying Base Table using the mapped key, lets you edit it, saves directly to SQL Server, and refreshes the View automatically.
  2. **Delete Row from Base Table**: Confirms and deletes the underlying row from the Base Table, then refreshes the View.
  3. **Open Separate Base Table Window**: Opens a full standalone CRUD window (`TableCrudWindow`) for the View's underlying Base Table (highlighting the selected record and syncing refreshes back to the View).

---

## Standalone Executables (Releases)

Pre-built standalone executables for **Windows (`HIMS-windows-x64.exe`)** and **Linux (`HIMS-linux-x64`)** are built automatically by GitHub Actions and published in **Releases**.

---

## Running from Source

### Requirements
- **Python 3.13+** (with `tkinter`)
- `pyodbc>=5.1.0` + Microsoft ODBC Driver 17/18 for SQL Server

### Launch
```bash
pip install -e .
python run.py
```

### Run Tests
```bash
pip install pytest
pytest -v
```
