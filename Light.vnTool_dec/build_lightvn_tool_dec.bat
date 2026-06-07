@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

call :find_python
if not defined PYTHON_CMD (
    echo 未检测到可用的 Python 3.10+。
    pause
    exit /b 1
)

%PYTHON_CMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
    echo Python 版本低于 3.10。
    %PYTHON_CMD% --version
    pause
    exit /b 1
)

where dotnet >nul 2>nul
if errorlevel 1 (
    echo 未检测到 .NET SDK。请安装 .NET 8 SDK 后重试。
    pause
    exit /b 1
)

if not exist "..\LightvnTools.csproj" (
    echo 未找到 ..\LightvnTools.csproj。请从仓库中的 Light.vnTool_dec 目录运行本脚本。
    pause
    exit /b 1
)

set "HELPER_DIR=lightvn_helper"
echo 正在构建 Light.vnTools helper...
dotnet publish "..\LightvnTools.csproj" -c Release -f net8.0 -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -o "%HELPER_DIR%"
if errorlevel 1 (
    echo Light.vnTools helper 构建失败。
    pause
    exit /b 1
)

if not exist "%HELPER_DIR%\LightvnTools.exe" (
    echo helper 构建后未找到 %HELPER_DIR%\LightvnTools.exe。
    pause
    exit /b 1
)

copy /Y "..\LICENSE" "%HELPER_DIR%\LICENSE-Light.vnTools-GPL-3.0.txt" >nul
(
    echo Light.vnTools helper
    echo Source: https://github.com/Manuforest/Light.vnTools
    echo License: GNU GPL 3.0 or later
) > "%HELPER_DIR%\NOTICE-Light.vnTools.txt"

set "BUILD_PY=.build_venv\Scripts\python.exe"
if not exist "%BUILD_PY%" (
    echo 正在创建独立打包环境 .build_venv...
    %PYTHON_CMD% -m venv ".build_venv"
    if errorlevel 1 (
        echo 创建虚拟环境失败。
        pause
        exit /b 1
    )
)

"%BUILD_PY%" -m pip install -U --default-timeout 120 --retries 5 pip
if errorlevel 1 (
    echo pip 更新失败。
    pause
    exit /b 1
)

"%BUILD_PY%" -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo 正在安装 PyInstaller...
    "%BUILD_PY%" -m pip install -U --default-timeout 120 --retries 5 --no-warn-script-location pyinstaller
    if errorlevel 1 (
        echo PyInstaller 安装失败。
        pause
        exit /b 1
    )
)

echo 正在打包 Light.vnTool_dec...
"%BUILD_PY%" "build_lightvn_tool_dec.py"
if errorlevel 1 (
    echo 打包失败。
    pause
    exit /b 1
)

echo.
echo 打包完成：%CD%\dist\Light.vnTool_dec.exe
pause
exit /b 0

:find_python
py -3.11 -c "import sys" >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_CMD=py -3.11"
    exit /b 0
)

py -3.10 -c "import sys" >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_CMD=py -3.10"
    exit /b 0
)

py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_CMD=py -3"
    exit /b 0
)

python -c "import sys" >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_CMD=python"
    exit /b 0
)

exit /b 1
