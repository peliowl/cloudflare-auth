@echo off
setlocal enabledelayedexpansion

echo ============================================
echo   Cloudflare Workers Local Dev Script
echo ============================================
echo.

:: Step 1: Check if wrangler.jsonc exists with real config
if not exist "wrangler.jsonc" (
    echo [ERROR] wrangler.jsonc not found.
    echo         Please create it from the template:
    echo         copy wrangler.jsonc.example wrangler.jsonc
    echo         Then fill in the real database_id and GOOGLE_CLIENT_ID, etc.
    exit /b 1
)

:: Step 2: Verify it contains real values (quick sanity check)
findstr /C:"<your-" wrangler.jsonc >nul 2>&1
if not errorlevel 1 (
    echo [ERROR] wrangler.jsonc still contains placeholder values.
    echo         Please replace all ^<your-...^> placeholders with real values.
    exit /b 1
)

:: Step 3: Check if .dev.vars exists (required for local secrets)
if not exist ".dev.vars" (
    echo [ERROR] .dev.vars not found.
    echo         Please create it from the template:
    echo         copy .dev.vars.example .dev.vars
    echo         Then fill in real secret values.
    exit /b 1
)

:: Step 4: Apply local D1 migrations
echo [1/3] Applying local D1 migrations ...
echo.
call npx wrangler d1 migrations apply DB --local
set MIGRATION_EXIT_CODE=!errorlevel!
echo.
if !MIGRATION_EXIT_CODE! neq 0 (
    echo       Migration FAILED with exit code !MIGRATION_EXIT_CODE!.
    exit /b !MIGRATION_EXIT_CODE!
)

:: Step 5: Start local dev server
echo [2/3] Starting local dev server ...
echo.
call npx wrangler dev
set DEV_EXIT_CODE=!errorlevel!
echo.

:: Step 6: Report result
echo [3/3] Result:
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
