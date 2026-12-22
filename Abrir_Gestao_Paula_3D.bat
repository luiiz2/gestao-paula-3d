@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Gestão Paula 3D
cd /d "%~dp0"

echo ========================================================
echo   Gestão Paula 3D — Inicializando o sistema
echo ========================================================
echo.

if not exist ".\.venv\Scripts\streamlit.exe" (
    echo [1/3] Ambiente virtual não encontrado. Preparando primeira execução...
    set "PYTHON_CMD="
    where python >nul 2>&1
    if not errorlevel 1 (
        python -c "import sys; raise SystemExit(0)" >nul 2>&1
        if not errorlevel 1 set "PYTHON_CMD=python"
    )
    if not defined PYTHON_CMD (
        where py >nul 2>&1
        if not errorlevel 1 set "PYTHON_CMD=py -3"
    )
    if not defined PYTHON_CMD (
        if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
            set PYTHON_CMD="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
        )
    )
    if not defined PYTHON_CMD (
        echo.
        echo [ERRO] Python não foi encontrado neste computador.
        echo Instale o Python 3.10 ou superior e tente novamente.
        echo.
        pause
        exit /b 1
    )

    echo [2/3] Criando ambiente virtual em .\.venv ...
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 (
        echo.
        echo [ERRO] Falha ao criar o ambiente virtual .venv.
        echo.
        pause
        exit /b 1
    )

    echo [3/3] Instalando dependências (requirements.txt)...
    ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
    ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [ERRO] Falha ao instalar as dependências do projeto.
        echo Verifique sua conexão com a internet e tente novamente.
        echo.
        pause
        exit /b 1
    )
    echo.
)

".\.venv\Scripts\python.exe" -c "import socket, sys; s = socket.socket(); r = s.connect_ex(('127.0.0.1', 8501)); s.close(); sys.exit(0 if r == 0 else 1)" >nul 2>&1
if not errorlevel 1 (
    echo O Gestão Paula 3D já está em execução na porta 8501!
    echo Abrindo http://localhost:8501 no navegador padrão...
    start "" "http://localhost:8501"
    exit /b 0
)

echo Gestão Paula 3D em execução! Mantenha esta janela aberta enquanto usa o sistema e feche-a para encerrar.
echo Endereço local: http://localhost:8501
echo.
".\.venv\Scripts\streamlit.exe" run app.py --server.port 8501 --server.headless false
if errorlevel 1 (
    echo.
    echo [ERRO] Não foi possível iniciar o sistema.
    echo.
    pause
    exit /b 1
)

endlocal
