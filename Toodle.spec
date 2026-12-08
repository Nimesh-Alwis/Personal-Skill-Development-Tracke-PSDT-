# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

root = Path(SPECPATH)
version = (root / "VERSION").read_text(encoding="utf-8").strip()
version_tuple = (*map(int, version.split(".")), 0)
icon = root / "cyber_mission" / "assets" / "toodle.ico"
metadata = VSVersionInfo(
    ffi=FixedFileInfo(filevers=version_tuple, prodvers=version_tuple, OS=0x40004, fileType=1),
    kids=[StringFileInfo([StringTable("040904B0", [
        StringStruct("CompanyName", "Nimesh Alwis"),
        StringStruct("FileDescription", "Personal Productivity & Task Management Application"),
        StringStruct("Comments", "Plan Better. Achieve More."),
        StringStruct("FileVersion", version),
        StringStruct("InternalName", "Toodle"),
        StringStruct("LegalCopyright", "Copyright © 2026 Nimesh Alwis"),
        StringStruct("OriginalFilename", "Toodle.exe"),
        StringStruct("ProductName", "Toodle"),
        StringStruct("ProductVersion", version),
    ])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])],
)
data = [
    (str(root / "frontend" / "dist"), "frontend/dist"),
    (str(root / "VERSION"), "."),
    (str(root / "cyber_mission" / "roadmap.json"), "cyber_mission"),
    (str(icon), "cyber_mission/assets"),
]
for extension in ("csv", "json", "md", "xlsx"):
    data.append((str(root / "templates" / f"toodle-project-template.{extension}"), "templates"))
for extension in ("csv", "json", "md", "txt", "xlsx"):
    data.append((str(root / "templates" / f"toodle-roadmap-example.{extension}"), "templates"))
for name in ("dm-sans-OFL.txt", "newsreader-OFL.txt"):
    data.append((str(root / "frontend" / "src" / "fonts" / name), "licenses"))
for package in ("customtkinter", "tzdata", "tkinterdnd2", "pythonnet", "clr_loader"):
    data += collect_data_files(package, excludes=["**/*.pdb"])

analysis = Analysis(
    [str(root / "desktop_main.py")],
    pathex=[str(root)],
    datas=data,
    hiddenimports=["pystray._win32", "matplotlib.backends.backend_tkagg"],
    hooksconfig={"matplotlib": {"backends": ["TkAgg"]}},
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz, analysis.scripts, [], exclude_binaries=True, name="Toodle",
    console=False, upx=False, icon=str(icon), version=metadata,
)
release_binaries = [entry for entry in analysis.binaries if not entry[0].lower().endswith(".pdb")]
release_data = [entry for entry in analysis.datas if not entry[0].lower().endswith(".pdb")]
coll = COLLECT(exe, release_binaries, release_data, upx=False, name="Toodle")
