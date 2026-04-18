@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [1/3] 检查 Python...
python --version
if errorlevel 1 (
  echo 未检测到 python，请先安装 Python 3.10+
  pause
  exit /b 1
)

echo [2/3] 升级 pip...
python -m pip install --upgrade pip

echo [3/3] 安装依赖...
python -m pip install -r requirements.txt

echo.
echo 依赖安装完成。
pause
