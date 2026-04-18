@echo off
chcp 65001 >nul
cd /d "%~dp0"

python yaobi_spot_scanner.py
if errorlevel 1 (
  echo.
  echo 运行失败，请先双击“安装依赖.bat”并检查报错信息。
)
pause
