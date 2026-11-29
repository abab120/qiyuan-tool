@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set PY=C:\Users\Administrator.SC-202011011119\AppData\Local\Programs\Python\Python312\python.exe
if not exist "%PY%" set PY=python

echo [1/2] 清理旧输出
if exist "dist\柒悁工具箱.exe" del /f /q "dist\柒悁工具箱.exe"

echo [2/2] PyInstaller onefile 打包
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "柒悁工具箱" --icon "src\favicon.ico" ^
  --add-data "src\legacy_main.pyc;." --add-data "src\updater.pyc;." --add-data "src\jihao_panel.pyc;." ^
  --add-data "src\tool.raw;." --add-data "src\reaction_test.raw;." --add-data "src\ai_panel.raw;." ^
  --add-data "src\favicon.ico;." --add-data "src\JiYuTrainer.exe;." ^
  --hidden-import psutil --hidden-import requests --hidden-import urllib3 ^
  --hidden-import certifi --hidden-import idna --hidden-import charset_normalizer ^
  --distpath "dist" --workpath "_work\build" --specpath "_work" ^
  "src\main.py"

if errorlevel 1 (
  echo 打包失败
  exit /b 1
)
echo.
echo 完成：dist\柒悁工具箱.exe
endlocal
