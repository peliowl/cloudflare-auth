# Generates python_modules/ for the Cloudflare Python Workers (Pyodide) runtime.
#
# python_modules/ is gitignored and must be regenerated once per machine, or after
# changing dependencies / running `uv lock`. On Windows, `uv run pywrangler sync`
# cannot resolve the Pyodide 0.28.3 (cp313) wheel set, because uv tries to query the
# wasm Pyodide interpreter (a Node.js shim) and fails. This script works around that
# by vendoring the pure-Python wheels ourselves and dropping in the Pyodide wasm
# build of pydantic_core.
#
# Requirements: uv on PATH (https://docs.astral.sh/uv/).
#
# Version mapping for wrangler.jsonc compatibility_date 2026-04-04:
#   Pyodide 0.28.3 -> Python 3.13 -> pydantic-core 2.27.2 (cp313 pyodide_2025_0)
# Keep these versions in sync with uv.lock if dependencies change.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$pyodide = '0.28.3'
$pydanticCoreWhl = 'pydantic_core-2.27.2-cp313-cp313-pyodide_2025_0_wasm32.whl'
$cdnUrl = "https://cdn.jsdelivr.net/pyodide/v$pyodide/full/$pydanticCoreWhl"

# Pure-Python runtime dependencies, pinned to the uv.lock versions.
$pureDeps = @(
    'fastapi==0.135.3',
    'pydantic==2.10.6',
    'starlette==1.0.0',
    'anyio==4.13.0',
    'idna==3.11',
    'typing-extensions==4.15.0',
    'typing-inspection==0.4.2',
    'annotated-types==0.7.0',
    'annotated-doc==0.0.4'
)

$target = Join-Path $root 'python_modules'
if (Test-Path $target) { Remove-Item -Recurse -Force $target }

Write-Host 'Installing pure-Python dependencies into python_modules ...'
uv pip install --target $target --no-deps --link-mode=copy $pureDeps

Write-Host "Downloading Pyodide wasm pydantic_core: $cdnUrl"
$tmp = Join-Path $root '.tmp_wheels'
New-Item -ItemType Directory -Path $tmp -Force | Out-Null
$whlPath = Join-Path $tmp 'pydantic_core.whl'
Invoke-WebRequest -Uri $cdnUrl -OutFile $whlPath -UseBasicParsing

Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::OpenRead($whlPath)
foreach ($entry in $zip.Entries) {
    $dest = Join-Path $target $entry.FullName
    $parent = Split-Path $dest -Parent
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    if (-not $entry.FullName.EndsWith('/')) {
        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $dest, $true)
    }
}
$zip.Dispose()
Remove-Item -Recurse -Force $tmp

# Verify the wasm shared object is present and no native Windows .pyd leaked in.
$so = Join-Path $target 'pydantic_core\_pydantic_core.cpython-313-wasm32-emscripten.so'
if (-not (Test-Path $so)) { throw "Expected Pyodide wasm pydantic_core .so not found: $so" }
$native = Get-ChildItem -Recurse $target -Filter '*.pyd' -ErrorAction SilentlyContinue
if ($native) { throw "Native Windows .pyd found in python_modules (will not load in Pyodide): $($native.FullName -join ', ')" }

Write-Host 'Done. python_modules/ is ready for scripts\dev.bat.'
