@echo off
setlocal enabledelayedexpansion

echo ============================================
echo   Cloudflare Workers Local Dev Script
echo ============================================
echo   One-click bootstrap after git clone / pull
echo.

:: Step 1: Check if wrangler.jsonc exists with real config
if not exist "wrangler.jsonc" (
    echo [ERROR] wrangler.jsonc not found.
    echo         It is gitignored; create it from the template:
    echo           copy wrangler.jsonc.example wrangler.jsonc
    echo         Then fill in the real database_id and GOOGLE_CLIENT_ID, etc.
    exit /b 1
)

findstr /C:"<your-" wrangler.jsonc >nul 2>&1
if not errorlevel 1 (
    echo [ERROR] wrangler.jsonc still contains placeholder values.
    echo         Please replace all ^<your-...^> placeholders with real values.
    exit /b 1
)

:: Step 2: Ensure .dev.vars exists (local secrets). Auto-create from template.
if not exist ".dev.vars" (
    if exist ".dev.vars.example" (
        echo [SETUP] .dev.vars not found - copying from .dev.vars.example ...
        copy /Y ".dev.vars.example" ".dev.vars" >nul
        echo         WARNING: .dev.vars now contains PLACEHOLDER secrets.
        echo         Edit .dev.vars and fill in real values for:
        echo           JWT_SECRET, GOOGLE_CLIENT_SECRET, RESEND_API_KEY,
        echo           RESEND_TEMPLATE_ID, TURNSTILE_SECRET_KEY
        echo         The dev server boots with placeholders, but auth endpoints
        echo         will not work correctly until real secrets are set.
        echo.
    ) else (
        echo [ERROR] .dev.vars not found and no .dev.vars.example template.
        echo         Please create .dev.vars manually with the required secrets.
        exit /b 1
    )
)

:: Step 3: Ensure Node.js dependencies (wrangler) are installed.
call npm --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm not found on PATH. Install Node.js ^>=22 first.
    exit /b 1
)

if not exist "node_modules\wrangler\package.json" (
    echo [SETUP] node_modules not found - running npm install ...
    echo.
    call npm install
    set NPM_EXIT=!errorlevel!
    if !NPM_EXIT! neq 0 (
        echo [ERROR] npm install failed with exit code !NPM_EXIT!.
        exit /b !NPM_EXIT!
    )
    echo.
)

:: Step 4: Ensure Python virtual env exists (used by the module sync script).
call uv --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] uv not found on PATH. Install uv: https://docs.astral.sh/uv/
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [SETUP] .venv not found - running uv sync ...
    echo.
    call uv sync
    set UV_EXIT=!errorlevel!
    if !UV_EXIT! neq 0 (
        echo [ERROR] uv sync failed with exit code !UV_EXIT!.
        exit /b !UV_EXIT!
    )
    echo.
)

:: Step 5: Ensure python_modules/ (Pyodide vendored deps) exist.
::         Fixes: ModuleNotFoundError: No module named 'fastapi'
::         python_modules/ is gitignored; generated once per machine, or after
::         changing dependencies / running uv lock. Re-run the sync script
::         manually if uv.lock dependency versions change.
set NEED_SYNC=0
if not exist "python_modules\fastapi" set NEED_SYNC=1
if not exist "python_modules\pydantic_core\_pydantic_core.cpython-313-wasm32-emscripten.so" set NEED_SYNC=1

if !NEED_SYNC! equ 1 (
    echo [SETUP] python_modules missing or incomplete - generating via sync script ...
    echo         ^(installs pure-Python deps + Pyodide wasm pydantic_core^)
    echo.
    powershell -ExecutionPolicy Bypass -File scripts\sync-python-modules.ps1
    set SYNC_EXIT=!errorlevel!
    if !SYNC_EXIT! neq 0 (
        echo [ERROR] python_modules sync failed with exit code !SYNC_EXIT!.
        exit /b !SYNC_EXIT!
    )
    echo.
)

:: Step 6: Apply local D1 migrations
echo [1/2] Applying local D1 migrations ...
echo.
call npx wrangler d1 migrations apply DB --local
set MIGRATION_EXIT_CODE=!errorlevel!
echo.
if !MIGRATION_EXIT_CODE! neq 0 (
    echo       Migration FAILED with exit code !MIGRATION_EXIT_CODE!.
    exit /b !MIGRATION_EXIT_CODE!
)

:: Step 7: Start local dev server
echo [2/2] Starting local dev server ...
echo.
call npx wrangler dev
set DEV_EXIT_CODE=!errorlevel!
echo.

:: Step 8: Report result
if !DEV_EXIT_CODE! equ 0 (
    echo       Dev server stopped gracefully.
) else (
    echo       Dev server exited with code !DEV_EXIT_CODE!.
    echo       Check the output above for details.
)

echo.
echo ============================================
endlocal
exit /b %DEV_EXIT_CODE%
