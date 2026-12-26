@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
for %%I in ("%ROOT_DIR%\..\Gestao_Paula_3D_Main") do set "MAIN_DIR=%%~fI"
set "VENV_PY=%ROOT_DIR%\.venv\Scripts\python.exe"
set "VENV_ST=%ROOT_DIR%\.venv\Scripts\streamlit.exe"
set "OUT_BI=%MAIN_DIR%\exports\powerbi_modelo_estrela"

if /i "%~1"=="--run-enxuta" goto RUN_ENXUTA
if /i "%~1"=="--run-completa" goto RUN_COMPLETA

title Gestão Paula 3D — Menu Principal
call :ENSURE_VENV
if errorlevel 1 exit /b 1

:MENU
cls
echo =================================================================
echo   Gestão Paula 3D — Escolha o modo de execução
echo =================================================================
echo.
echo   [1] Abrir Versão Enxuta (Cloud)             — porta 8501
echo   [2] Abrir Versão Completa (Main - 8 páginas) — porta 8502
echo   [3] Abrir AS DUAS ao mesmo tempo            — 8501 e 8502
echo   [4] Gerar/Atualizar Tabelas do Power BI (ETL da main)
echo   [0] Sair
echo.
set "OPCAO="
set /p "OPCAO=Digite a opção desejada e pressione Enter: "

if "%OPCAO%"=="1" (
    call :CHECK_PORT_AND_LAUNCH 8501 "Gestão Paula 3D - Enxuta (8501)" "%ROOT_DIR%" --run-enxuta
    echo.
    timeout /t 2 /nobreak >nul
    goto MENU
)
if "%OPCAO%"=="2" (
    call :ENSURE_MAIN_WORKTREE
    if errorlevel 1 (
        pause
        goto MENU
    )
    call :CHECK_PORT_AND_LAUNCH 8502 "Gestão Paula 3D - Completa (8502)" "%MAIN_DIR%" --run-completa
    echo.
    timeout /t 2 /nobreak >nul
    goto MENU
)
if "%OPCAO%"=="3" (
    call :ENSURE_MAIN_WORKTREE
    if errorlevel 1 (
        pause
        goto MENU
    )
    call :CHECK_PORT_AND_LAUNCH 8501 "Gestão Paula 3D - Enxuta (8501)" "%ROOT_DIR%" --run-enxuta
    timeout /t 2 /nobreak >nul
    call :CHECK_PORT_AND_LAUNCH 8502 "Gestão Paula 3D - Completa (8502)" "%MAIN_DIR%" --run-completa
    echo.
    timeout /t 2 /nobreak >nul
    goto MENU
)
if "%OPCAO%"=="4" (
    call :RUN_ETL_BI
    echo.
    pause
    goto MENU
)
if "%OPCAO%"=="0" (
    echo Encerrando menu...
    exit /b 0
)

echo.
echo Opção inválida. Tente novamente.
timeout /t 2 /nobreak >nul
goto MENU

:RUN_ENXUTA
title Gestão Paula 3D - Versão Simples (8501)
cd /d "%ROOT_DIR%"
call :ENSURE_VENV
if errorlevel 1 exit /b 1
"%VENV_PY%" -c "import socket, sys; s = socket.socket(); s.settimeout(0.5); r = s.connect_ex(('127.0.0.1', 8501)); s.close(); sys.exit(0 if r == 0 else 1)" >nul 2>&1
if not errorlevel 1 (
    echo [INFO] O sistema já está aberto! Abrindo no navegador...
    start "" "http://localhost:8501"
    exit /b 0
)
echo =================================================================
echo   Gestão Paula 3D — Versão Simples (Cloud)
echo =================================================================
echo Gestão Paula 3D em execução! Mantenha esta janela aberta enquanto usa o sistema e feche-a para encerrar.
echo Endereço local: http://localhost:8501
echo.
"%VENV_ST%" run app.py --server.port 8501 --server.headless false
if errorlevel 1 (
    echo.
    echo [ERRO] Não foi possível iniciar o Gestão Paula 3D.
    pause
    exit /b 1
)
exit /b 0

:RUN_COMPLETA
title Gestão Paula 3D - Completa (8502)
cd /d "%MAIN_DIR%"
echo =================================================================
echo   Gestão Paula 3D — Versão Completa (Main - 8 páginas)
echo =================================================================
echo Gestão Paula 3D em execução! Mantenha esta janela aberta enquanto usa o sistema e feche-a para encerrar.
echo Endereço local: http://localhost:8502
echo.
"%VENV_ST%" run app.py --server.address 127.0.0.1 --server.port 8502 --server.headless false
if errorlevel 1 (
    echo.
    echo [ERRO] Não foi possível iniciar a Versão Completa.
    pause
    exit /b 1
)
exit /b 0

:ENSURE_VENV
if exist "%VENV_ST%" exit /b 0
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
    echo [ERRO] Falha ao criar o ambiente virtual .venv.
    pause
    exit /b 1
)
echo [3/3] Instalando dependências (requirements.txt)...
"%VENV_PY%" -m pip install --upgrade pip
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERRO] Falha ao instalar as dependências do projeto.
    pause
    exit /b 1
)
exit /b 0

:ENSURE_MAIN_WORKTREE
if exist "%MAIN_DIR%\app.py" exit /b 0
echo.
echo Pasta da versão completa (main) não encontrada. Recriando git worktree em:
echo   %MAIN_DIR%
git worktree add "%MAIN_DIR%" main
if errorlevel 1 (
    echo [ERRO] Não foi possível criar o worktree da branch main.
    exit /b 1
)
exit /b 0

:CHECK_PORT_AND_LAUNCH
set "CHK_PORT=%~1"
set "CHK_TITLE=%~2"
set "CHK_DIR=%~3"
set "CHK_FLAG=%~4"
"%VENV_PY%" -c "import socket, sys; s = socket.socket(); s.settimeout(0.5); r = s.connect_ex(('127.0.0.1', %CHK_PORT%)); s.close(); sys.exit(0 if r == 0 else 1)" >nul 2>&1
if not errorlevel 1 (
    echo [INFO] Porta %CHK_PORT% já está em uso. Abrindo http://localhost:%CHK_PORT% ...
    start "" "http://localhost:%CHK_PORT%"
    exit /b 0
)
echo [INFO] Iniciando %CHK_TITLE% ...
start "%CHK_TITLE%" /D "%CHK_DIR%" "%~f0" %CHK_FLAG%
exit /b 0

:RUN_ETL_BI
call :ENSURE_MAIN_WORKTREE
if errorlevel 1 exit /b 1
echo.
echo =================================================================
echo   Gerando/Atualizando Tabelas do Power BI (ETL da main)
echo =================================================================
set "REAL_DB=%LOCALAPPDATA%\Paula3DGestao\data\paula3d.db"
set "USE_REAL=0"
if exist "%REAL_DB%" (
    "%VENV_PY%" -c "import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); n = c.execute('SELECT COUNT(*) FROM orders').fetchone()[0]; c.close(); sys.exit(0 if n > 0 else 1)" "%REAL_DB%" >nul 2>&1
    if not errorlevel 1 set "USE_REAL=1"
)
pushd "%MAIN_DIR%"
if "%USE_REAL%"=="1" (
    echo [INFO] Banco real detectado com pedidos. Exportando modo privado para:
    echo   %OUT_BI%
    "%VENV_PY%" scripts\export_bi_dataset.py --db-path "%REAL_DB%" --mode private --output-dir "%OUT_BI%"
) else (
    echo [INFO] Sem pedidos reais em %%LOCALAPPDATA%%\Paula3DGestao. Exportando base sintética para:
    echo   %OUT_BI%
    "%VENV_PY%" scripts\export_bi_dataset.py --from-synthetic --mode portfolio --output-dir "%OUT_BI%"
)
set "ETL_CODE=%ERRORLEVEL%"
popd
if not "%ETL_CODE%"=="0" (
    echo [ERRO] Falha ao executar o ETL do Power BI.
    exit /b 1
)
echo.
echo [OK] Tabelas prontas em: %OUT_BI%
echo [OK] Arquivos DAX/M em:  %MAIN_DIR%\bi\
explorer "%OUT_BI%"
exit /b 0
