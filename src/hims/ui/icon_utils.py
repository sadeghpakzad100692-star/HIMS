"""Window icon resolution and application helpers for HIMS (source and PyInstaller)."""

from __future__ import annotations

import os
import sys
import tkinter as tk
from pathlib import Path

ASSETS_SOURCE_DIR = Path(__file__).resolve().parent.parent / "assets"


def get_assets_dir() -> Path:
    """Return HIMS assets directory in source tree or frozen PyInstaller bundle."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "hims" / "assets"
        if bundled.is_dir():
            return bundled
    return ASSETS_SOURCE_DIR


def apply_window_icon(window: tk.Tk | tk.Toplevel, default: bool = False) -> None:
    """Apply HIMS .ico (Windows) and .png (cross-platform) icon to a Tk window safely."""
    assets_dir = get_assets_dir()
    ico_path = assets_dir / "hims.ico"
    png_path = assets_dir / "hims.png"

    if os.name == "nt" and ico_path.is_file():
        try:
            window.iconbitmap(default=str(ico_path)) if default else window.iconbitmap(str(ico_path))
        except tk.TclError:
            pass

    if png_path.is_file():
        try:
            photo = tk.PhotoImage(file=str(png_path))
            window.iconphoto(default, photo)
            # Keep a reference to prevent garbage collection of the Tk PhotoImage
            setattr(window, "_hims_icon_image", photo)
        except tk.TclError:
            pass
