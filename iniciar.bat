@echo off
chcp 65001 > nul
echo ========================================================
echo       Alarma de Diario - Detector Hibrido (Windows)
echo ========================================================
echo.

cd /d "%~dp0"

set "PYTHON_CMD="
python -c "import cv2, torch" >nul 2>nul
if %errorlevel% equ 0 (
    set "PYTHON_CMD=python"
) else (
    python -c "import cv2" >nul 2>nul
    if %errorlevel% equ 0 (
        set "PYTHON_CMD=python"
    ) else (
        if exist "venv\Scripts\python.exe" (
            set "PYTHON_CMD=venv\Scripts\python.exe"
        ) else (
            set "PYTHON_CMD=python"
        )
    )
)

echo Usando interprete: %PYTHON_CMD%
echo Arrancando servidor web en http://localhost:8000 ...
echo Fuente de video: Camara IP SRT (srt://192.168.10.188:10005)
echo.

"%PYTHON_CMD%" hibrido\server.py %*

echo.
echo Servidor detenido.
pause