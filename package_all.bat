@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title FaceAttendance 完整打包工具

echo ============================================================
echo        人脸识别考勤系统 - 完整打包工具  v1.1.0
echo   依赖检查 - PyInstaller - 签名 - Inno Setup 安装包
echo ============================================================
echo.

cd /d "%~dp0"

:: ── 检查 Python ──
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [X] 未找到 Python，请先安装 Python 3.8+ 并勾选 Add to PATH
    pause & exit /b 1
)

:: ── 第1步：安装依赖 ──
echo [1/5] 安装/检查依赖...
python -m pip install --upgrade pip >nul 2>nul
python -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo.
    echo [X] 依赖安装失败。若是 dlib 报错，请改用预编译 wheel：
    echo     pip install dlib-19.24.0-cpXXX-cpXXX-win_amd64.whl
    echo     （cpXXX 换成你的 Python 版本，如 cp312，用 python -V 查看）
    pause & exit /b 1
)
echo [OK] 依赖就绪
echo.

:: ── 第2步：清理旧产物 ──
echo [2/5] 清理旧构建产物...
if exist "build"      rmdir /s /q "build"
if exist "dist"       rmdir /s /q "dist"
if exist "installer_output" rmdir /s /q "installer_output"
echo [OK] 已清理
echo.

:: ── 第3步：PyInstaller 打包 ──
echo [3/5] PyInstaller 打包中（约 1-3 分钟）...
pyinstaller FaceAttendance.spec --noconfirm
if %errorlevel% neq 0 (
    echo [X] PyInstaller 打包失败
    pause & exit /b 1
)
if not exist "dist\FaceAttendance\FaceAttendance.exe" (
    echo [X] 未找到生成的 exe，请检查 spec
    pause & exit /b 1
)
echo [OK] 已生成 dist\FaceAttendance\
echo.

:: ── 第4步：VC++ 运行库提示 + 可选签名 ──
echo [4/5] 检查附加组件...
if exist "redist\VC_redist.x64.exe" (
    echo [OK] 已附带 VC++ 运行库，安装包会自动检测并安装
) else (
    echo [i]  未附带 VC_redist.x64.exe
    echo     建议下载后放入 redist\ 目录，目标机器缺库时可自动安装：
    echo     https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist
)
if exist "cert\mycert.pfx" (
    echo [OK] 检测到代码签名证书 cert\mycert.pfx
    echo     请确认 installer.iss 顶部的 SignTool / CertPfx 配置已取消注释
) else (
    echo [i]  未发现代码签名证书，跳过签名（安装包仍可正常使用）
)
echo.

:: ── 第5步：定位 Inno Setup 并生成安装包 ──
echo [5/5] 检查 Inno Setup...
set "ISCC="
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files\Inno Setup 6\ISCC.exe"        set "ISCC=C:\Program Files\Inno Setup 6\ISCC.exe"

if "%ISCC%"=="" (
    echo [!] 未检测到 Inno Setup 6，跳过安装包生成。
    echo     可直接分发：dist\FaceAttendance\ 整个文件夹
    echo     要生成安装包请安装 https://jrsoftware.org/isdl.php 后重试
    goto :done
)

echo     正在生成安装包...
"%ISCC%" installer.iss
if %errorlevel% neq 0 (
    echo [X] 安装包生成失败，请查看上方 Inno Setup 报错
    pause & exit /b 1
)
echo [OK] 安装包已生成
echo.

:done
echo ============================================================
echo   打包完成！
if not "%ISCC%"=="" (
    echo   安装包：  installer_output\FaceAttendance_Setup_1.1.0.exe
)
echo   免安装版：dist\FaceAttendance\   （整个文件夹拷走即可运行）
echo   数据目录：%%LOCALAPPDATA%%\FaceAttendance\data
echo ============================================================
echo.
echo 发布前务必做两件事：
echo   1. 在一台「干净」的 Windows 上实测安装包（无 Python、无 VC++ 的环境最佳）
echo   2. 修改 installer.iss 里的 AppId，或保留原值以支持覆盖升级
echo.
pause
