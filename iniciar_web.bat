@echo off
cd /d "%~dp0backend"

if not exist "venv\Scripts\python.exe" (
    echo Creando el entorno virtual...
    python -m venv venv
    if errorlevel 1 (
        echo [ERROR] No se encuentra Python. Instalalo marcando "Add python.exe to PATH".
        pause
        exit /b 1
    )
)

echo Comprobando dependencias (la primera vez tarda unos minutos)...
venv\Scripts\python.exe -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo [ERROR] No se pudieron instalar las dependencias. Revisa tu conexion a internet.
    pause
    exit /b 1
)

start "" /min cmd /c "ping -n 6 127.0.0.1 >nul & start http://127.0.0.1:8080"

echo.
echo  Verify Web funcionando en http://127.0.0.1:8080
echo  Para pararlo: cierra esta ventana o pulsa Ctrl + C
echo.
venv\Scripts\python.exe main.py
pause
