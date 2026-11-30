@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title FaceAttendance 一键上传 GitHub

echo ============================================
echo   FaceAttendance 一键上传 GitHub
echo ============================================
echo.

:: ---- 检查 git ----
where git >nul 2>&1
if errorlevel 1 (
    echo [X] 没找到 git，请先安装：https://git-scm.com/download/win
    pause & exit /b 1
)

:: ---- 询问仓库地址 ----
set /p REPO=请粘贴你的仓库地址（例 https://github.com/你的用户名/FaceAttendance.git）：
if "%REPO%"=="" ( echo [X] 地址不能为空 & pause & exit /b 1 )

:: ---- 询问 Pages 主页用的仓库 HTTPS 地址 ----
set /p HOMEURL=请粘贴仓库主页地址（例 https://github.com/你的用户名/FaceAttendance，留空跳过）：
if not "%HOMEURL%"=="" (
    powershell -NoProfile -Command ^
      "$p='docs\index.html'; $t=Get-Content $p -Raw -Encoding UTF8; $t=$t -replace 'https://github.com/你的用户名/FaceAttendance', '%HOMEURL%'; Set-Content $p $t -Encoding UTF8"
    echo [OK] 已把主页里的链接替换成 %HOMEURL%
)

:: ---- 初始化 ----
if not exist ".git" (
    git init
    git branch -M main
    echo [OK] 已初始化仓库
)

git add .
git commit -m "🎉 Initial release v1.1.0"
if errorlevel 1 echo [i] 没有需要提交的改动，继续…

git remote remove origin >nul 2>&1
git remote add origin %REPO%
echo [OK] 已关联远程：%REPO%
echo.

echo 接下来推送到 GitHub（首次可能需要登录）…
git push -u origin main
if errorlevel 1 (
    echo.
    echo [X] 推送失败。常见原因：
    echo     1^) 没登录 —— 弹出窗口里用浏览器登录，或改用 Personal Access Token 当密码
    echo     2^) 远程仓库已有文件 —— 先跑：git pull origin main --allow-unrelated-histories
    pause & exit /b 1
)

echo.
echo ============================================
echo   [OK] 代码已上传！
echo.
echo   下一步：打 tag 触发自动打包
echo     git tag v1.1.0
echo     git push origin v1.1.0
echo.
echo   然后到仓库 Actions 页看进度，跑完自动出现在 Releases。
echo ============================================
pause
