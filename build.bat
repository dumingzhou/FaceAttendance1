@echo off
chcp 65001 >nul
echo ============================================================
echo   🤖 人脸识别考勤打卡系统 - Windows 打包脚本
echo ============================================================
echo.

:: 检查 Python
python --version >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo ❌ 未找到 Python，请先安装 Python 3.8+ 并加入 PATH
    pause
    exit /b 1
)

echo 📦 步骤 1/3: 安装/更新打包依赖...
pip install pyinstaller openpyxl -q

echo.
echo 📦 步骤 2/3: 检查核心依赖...
pip show opencv-python face-recognition numpy Pillow >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo ⚠️  部分核心依赖缺失，正在安装...
    pip install opencv-python face-recognition numpy Pillow
)

echo.
echo 🔨 步骤 3/3: 开始打包...
echo.

:: 清理旧的构建文件
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"

:: 执行打包
pyinstaller FaceAttendance.spec --clean

if %ERRORLEVEL% equ 0 (
    echo.
    echo ============================================================
    echo   ✅ 打包完成！
    echo   📁 输出目录: dist\FaceAttendance\
    echo   🚀 运行方式: 双击 dist\FaceAttendance\FaceAttendance.exe
    echo ============================================================
) else (
    echo.
    echo ❌ 打包失败，请检查错误信息
)

echo.
pause
