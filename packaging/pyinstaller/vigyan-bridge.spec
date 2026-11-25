# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir spec for Vigyan Pro Sovereign Bridge Sidecar (vigyan-bridge)."""

import os
import sys

spec_dir = os.path.abspath(SPECPATH)
repo_root = os.path.abspath(os.path.join(spec_dir, "..", ".."))
src_dir = os.path.join(repo_root, "src")

hidden_imports = [
    "bridge_server",
    "chat_stream",
    "derivation_receipt",
    "ingest_engine",
    "llama_supervisor",
    "model_store",
    "receipt_pdf",
    "runtime",
    "stem_engine",
    "version",
    "vigyan_hardware",
    "win_job",
    "sympy",
    "pint",
    "psutil",
    "PIL",
    "huggingface_hub",
]

excludes = [
    "tkinter",
    "gi",
    "PyQt5",
    "PyQt6",
    "PySide6",
    "pytest",
    "hypothesis",
    "matplotlib",
    "IPython",
    "notebook",
]

a = Analysis(
    [os.path.join(src_dir, "sidecar_main.py")],
    pathex=[src_dir],
    binaries=[],
    datas=[],
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="vigyan-bridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="vigyan-bridge",
)
