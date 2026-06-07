@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

call :find_python
if not defined PYTHON_CMD (
    echo 未检测到可用的 Python 3.10+。
    echo 请先安装 Python 3.10 或更新版本，或确认 Windows py 启动器可用。
    pause
    exit /b 1
)

%PYTHON_CMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
    echo 检测到 Python，但版本低于 3.10：
    %PYTHON_CMD% --version
    pause
    exit /b 1
)

if not exist "dec_classifier_app.py" (
    echo 未找到 dec_classifier_app.py。
    pause
    exit /b 1
)

%PYTHON_CMD% "dec_classifier_app.py"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo 程序异常退出，错误码：%EXIT_CODE%
)

pause
exit /b %EXIT_CODE%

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
