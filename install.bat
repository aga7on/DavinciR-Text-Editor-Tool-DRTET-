@echo off
set SCRIPT_DIR=%~dp0
set RESOLVE_SUPPORT_PATH="C:\ProgramData\Blackmagic Design\DaVinci Resolve\Fusion\Scripts\Utility"
set SCRIPT_TARGET_PATH="C:\ProgramData\Blackmagic Design\DaVinci Resolve\Fusion\Scripts\Utility"

echo.
echo === Проверка Python ===
python --version 2>NUL
if %errorlevel% neq 0 (
    echo.
    echo. Ошибка: Python не найден. Пожалуйста, установите Python 3.6+ с официального сайта.
    pause
    exit /b 1
)

echo.
echo === Установка зависимостей (pip) ===
python -m pip install -r "%SCRIPT_DIR%requirements.txt"
if %errorlevel% neq 0 (
    echo.
    echo. Ошибка при установке зависимостей. Проверьте подключение к интернету.
    pause
    exit /b 1
)

echo.
echo === Копирование скрипта в директорию Resolve ===
if not exist "%SCRIPT_TARGET_PATH%" (
    echo.
    echo. Ошибка: Не найдена директория скриптов DaVinci Resolve:
    echo. %SCRIPT_TARGET_PATH%
    echo. Убедитесь, что DaVinci Resolve Studio установлен.
    pause
    exit /b 1
)

xcopy "%SCRIPT_DIR%*.py" "%SCRIPT_TARGET_PATH%" /Y /S /I /Q
if %errorlevel% neq 0 (
    echo.
    echo. Ошибка при копировании файлов.
    pause
    exit /b 1
)

echo.
echo. Установка завершена!
echo. Скрипт доступен в DaVinci Resolve: Workspace -> Scripts -> AutoTranscriber
echo.
pause