# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec 文件 —— 人脸识别考勤打卡系统
打包命令: pyinstaller FaceAttendance.spec
"""

import sys
from pathlib import Path

block_cipher = None

# 项目根目录
ROOT = Path(SPECPATH)

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        # 应用图标（打包后通过 resource_path 读取）
        (str(ROOT / "app.ico"), "."),
    ],
    hiddenimports=[
        # 系统托盘
        "pystray",
        "pystray._win32",
        "PIL.Image",
        # face_recognition 内部依赖
        "face_recognition",
        "face_recognition.api",
        "face_recognition_models",
        # dlib
        "dlib",
        # OpenCV
        "cv2",
        "cv2.data",
        # numpy
        "numpy",
        "numpy.core._methods",
        "numpy.lib.format",
        # PIL
        "PIL",
        "PIL._tkinter_finder",
        # openpyxl
        "openpyxl",
        "openpyxl.styles",
        "openpyxl.utils",
        # tkinter
        "tkinter",
        "tkinter.ttk",
        "tkinter.messagebox",
        "tkinter.filedialog",
        # 自动更新检查（check_update 里局部 import，需显式声明）
        "urllib.request",
        "webbrowser",
        "json",
        "ssl",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 排除不需要的大包，减小体积
        "matplotlib",
        "scipy",
        "pandas",
        "jupyter",
        "notebook",
        "IPython",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FaceAttendance",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # 不显示控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "app.ico"),  # 应用图标
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="FaceAttendance",
)
