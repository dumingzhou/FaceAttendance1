@echo off
chcp 65001 >nul
echo ============================================================
echo   🤖 人脸识别考勤打卡系统 - 单文件打包 (OneFile 模式)
echo   ⚠️  单文件模式启动稍慢，但只生成一个 .exe
echo ============================================================
echo.

python --version >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo ❌ 未找到 Python，请先安装 Python 3.8+
    pause
    exit /b 1
)

echo 📦 安装依赖...
pip install pyinstaller openpyxl opencv-python face-recognition numpy Pillow -q

echo.
echo 🔨 开始单文件打包（可能需要几分钟）...

if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"

pyinstaller ^
    --onefile ^
    --windowed ^
    --name "FaceAttendance" ^
    --hidden-import face_recognition ^
    --hidden-import face_recognition.api ^
    --hidden-import face_recognition_models ^
    --hidden-import dlib ^
    --hidden-import cv2 ^
    --hidden-import cv2.data ^
    --hidden-import numpy ^
    --hidden-import PIL ^
    --hidden-import PIL._tkinter_finder ^
    --hidden-import openpyxl ^
    --hidden-import openpyxl.styles ^
    --hidden-import openpyxl.utils ^
    --hidden-import tkinter ^
    --hidden-import tkinter.ttk ^
    --exclude-module matplotlib ^
    --exclude-module scipy ^
    --exclude-module pandas ^
    --clean ^
    app.py

if %ERRORLEVEL% equ 0 (
    echo.
    echo ============================================================
    echo   ✅ 单文件打包完成！
    echo   📁 输出: dist\FaceAttendance.exe
    echo   🚀 双击即可运行
    echo ============================================================
) else (
    echo ❌ 打包失败
)

echo.
pause
