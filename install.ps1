<#
.SYNOPSIS
    Instalador Multi-Distribución del Ecosistema Anything Everything Can Believe (`aecb-agy`, `aecb-cc`, `aecb-llm`, `aecb-secdev`).
.DESCRIPTION
    Permite desplegar de forma interactiva o parametrizada cualquiera de los 4 plugins autocontenidos:
      - aecb-agy (alias: agy)       : Plugin base para Google Antigravity & Gemini (~/.gemini/config/plugins/aecb-agy).
      - aecb-cc  (alias: cc, claude): Plugin base para Claude Code (marketplace local aecb). Con -Destination copia CLAUDE.md + .claude/.
      - aecb-llm (alias: llm)       : Addon opcional de conector LLM (servidor MCP aecb-llm) para ambos harnesses.
      - aecb-secdev (alias: secdev) : Addon opcional autónomo de desarrollo seguro E2E, privacidad RGPD y QA ($0).
.PARAMETER Target
    aecb-agy | agy | aecb-cc | cc | claude | aecb-llm | llm | aecb-secdev | secdev
.PARAMETER Profile
    minimal (por defecto: Nivel 1 Global con perfil generic) | full (catálogo completo <= 140c)
.PARAMETER Destination
    Directorio destino en Antigravity para aecb-agy / aecb-llm / aecb-secdev, o ruta de proyecto para aecb-cc.
.PARAMETER NoPlugin
    Omitir registro/instalación automática como plugin en Claude Code CLI.
.PARAMETER NoRegisterMcp
    aecb-llm: no registrar automáticamente el servidor MCP aecb-llm en mcp_config.json.
#>
param(
    [ValidateSet("agy", "aecb-agy", "cc", "aecb-cc", "claude", "llm", "aecb-llm", "secdev", "aecb-secdev")]
    [string]$Target = "aecb-agy",

    [ValidateSet("minimal", "full")]
    [string]$Profile = "minimal",

    [string]$Destination,

    [switch]$NoPlugin,

    [switch]$NoRegisterMcp
)

$ErrorActionPreference = "Stop"
$ScriptRoot = $PSScriptRoot
$PyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PyCmd) { $PyCmd = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $PyCmd) { throw "Python 3 es necesario en el PATH." }
$Py = $PyCmd.Source

$canonical = switch ($Target) {
    { $_ -in @("agy", "aecb-agy") } { "aecb-agy" }
    { $_ -in @("cc", "aecb-cc", "claude") } { "aecb-cc" }
    { $_ -in @("llm", "aecb-llm") } { "aecb-llm" }
    { $_ -in @("secdev", "aecb-secdev") } { "aecb-secdev" }
}
if ($Target -eq "claude") {
    Write-Warning "El target 'claude' está deprecado por nombres reservados; usa 'aecb-cc' o 'cc'."
}

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "    ANYTHING EVERYTHING CAN BELIEVE (AECB-* MULTI-PLUGIN INSTALLER)   " -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "Distribución seleccionada: $canonical | Perfil: $Profile" -ForegroundColor Yellow


switch ($canonical) {
    "aecb-cc" {
        $sourceDir = Join-Path $ScriptRoot "aecb-cc"
        Write-Host "[+] Sincronizando aecb-cc desde la raíz del repositorio..." -ForegroundColor Green
        & $Py (Join-Path $ScriptRoot "scripts\py\sync_harness.py") --repo-root $ScriptRoot
        if ($LASTEXITCODE -ne 0) { throw "Falló la sincronización de aecb-cc." }

        & $Py (Join-Path $ScriptRoot "scripts\py\install_manifest.py") write --dest $sourceDir --harness claude --profile full --repo-root $ScriptRoot

        $runtimeAgentsDir = Join-Path $sourceDir ".agents"
        if (Test-Path $runtimeAgentsDir) {
            Remove-Item -Path $runtimeAgentsDir -Recurse -Force -ErrorAction SilentlyContinue
        }
        if ($NoPlugin) {
            Write-Host "[i] -NoPlugin: se omite la instalación del plugin en Claude Code." -ForegroundColor Yellow
        } elseif (Get-Command claude -ErrorAction SilentlyContinue) {
            Write-Host "[+] Registrando marketplace local e instalando aecb-cc en Claude Code..." -ForegroundColor Green
            claude plugin marketplace add $sourceDir
            claude plugin install aecb-cc@aecb
        } else {
            Write-Host "[!] No se encontró el CLI 'claude'. Instala el plugin manualmente con:" -ForegroundColor Yellow
            Write-Host "    claude plugin marketplace add `"$sourceDir`"" -ForegroundColor Yellow
            Write-Host "    claude plugin install aecb-cc@aecb" -ForegroundColor Yellow
        }

        if ($Destination) {
            $templateDir = Join-Path $sourceDir "project-template"
            Write-Host "[+] Copiando plantilla de proyecto (CLAUDE.md + .claude/) a: $Destination" -ForegroundColor Green
            if (-not (Test-Path $Destination)) {
                New-Item -ItemType Directory -Force -Path $Destination | Out-Null
            }
            Copy-Item -Path (Join-Path $templateDir "CLAUDE.md") -Destination $Destination -Force
            $srcReview = Join-Path $templateDir "REVIEW.md"
            $dstReview = Join-Path $Destination "REVIEW.md"
            if ((Test-Path $srcReview) -and (-not (Test-Path $dstReview))) {
                Copy-Item -Path $srcReview -Destination $dstReview -Force
            }
            $srcClaudeDir = Join-Path $templateDir ".claude"
            $dstClaudeDir = Join-Path $Destination ".claude"
            if (-not (Test-Path $dstClaudeDir)) {
                New-Item -ItemType Directory -Force -Path $dstClaudeDir | Out-Null
            }
            Get-ChildItem -Path $srcClaudeDir -Recurse -File | ForEach-Object {
                $rel = $_.FullName.Substring($srcClaudeDir.Length).TrimStart('\', '/')
                $dstFile = Join-Path $dstClaudeDir $rel
                if ($rel -eq "settings.json" -and (Test-Path $dstFile)) {
                    Write-Host "[i] Se conserva $dstFile existente." -ForegroundColor Yellow
                    return
                }
                $parent = Split-Path -Parent $dstFile
                if (-not (Test-Path $parent)) {
                    New-Item -ItemType Directory -Force -Path $parent | Out-Null
                }
                Copy-Item -Path $_.FullName -Destination $dstFile -Force
            }
        }
        Write-Host "[OK] Distribución aecb-cc lista." -ForegroundColor Green
    }
    "aecb-agy" {
        if (-not $Destination) {
            $Destination = Join-Path $HOME ".gemini\config\plugins\aecb-agy"
        }
        Write-Host "[+] Desplegando plugin aecb-agy en: $Destination" -ForegroundColor Green
        $syncScript = Join-Path $ScriptRoot "scripts\ps1\aecb-sync.ps1"
        $phase = if ($Profile -eq "full") { "all" } else { "generic" }
        pwsh -NoProfile -File $syncScript -Phase $phase -Destination $Destination -Clean
        if ($LASTEXITCODE -ne 0) { throw "Falló la sincronización de aecb-agy ($LASTEXITCODE)." }
        Write-Host "[OK] Plugin aecb-agy instalado en Antigravity bajo perfil '$Profile'." -ForegroundColor Green
    }
    "aecb-llm" {
        $llmSource = Join-Path $ScriptRoot "aecb-llm"
        & $Py (Join-Path $ScriptRoot "scripts\py\sync_harness.py") --repo-root $ScriptRoot
        if ($LASTEXITCODE -ne 0) { throw "Falló la sincronización de aecb-llm." }
        if (-not $Destination) {
            $Destination = Join-Path $HOME ".gemini\config\plugins\aecb-llm"
        }
        Write-Host "[+] Antigravity: copiando aecb-llm a $Destination" -ForegroundColor Green
        New-Item -ItemType Directory -Force -Path $Destination | Out-Null
        Copy-Item -Path (Join-Path $llmSource "*") -Destination $Destination -Recurse -Force
        Get-ChildItem -Path $Destination -Recurse -Directory -Include "__pycache__", "tests" -ErrorAction SilentlyContinue |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        $llmHooksDst = Join-Path $Destination "hooks.json"
        if (Test-Path $llmHooksDst) {
            $pluginRootFwd = $Destination -replace '\\', '/'
            $hooksText = (Get-Content -Raw -Encoding utf8 $llmHooksDst).Replace('${AECB_PLUGIN_ROOT}', $pluginRootFwd)
            [System.IO.File]::WriteAllText($llmHooksDst, $hooksText, [System.Text.UTF8Encoding]::new($false))
        }
        if (-not $NoRegisterMcp) {
            & $Py (Join-Path $Destination "scripts\py\aecb_llm.py") register-agy
            if ($LASTEXITCODE -ne 0) { Write-Warning "No se pudo registrar aecb-llm en mcp_config.json." }
        }
        if ($NoPlugin) {
            Write-Host "[i] -NoPlugin: se omite la instalación del plugin en Claude Code." -ForegroundColor Yellow
        } elseif (Get-Command claude -ErrorAction SilentlyContinue) {
            Write-Host "[+] Claude Code: registrando el marketplace aecb-llm e instalando el plugin..." -ForegroundColor Green
            claude plugin marketplace add $llmSource
            claude plugin install aecb-llm@aecb-llm
        } else {
            Write-Host "[!] No se encontró el CLI 'claude'. Instala el plugin manualmente con:" -ForegroundColor Yellow
            Write-Host "    claude plugin marketplace add `"$llmSource`"" -ForegroundColor Yellow
            Write-Host "    claude plugin install aecb-llm@aecb-llm" -ForegroundColor Yellow
        }
        Write-Host "[OK] aecb-llm listo. Configúralo con: python $Destination\scripts\py\aecb_llm.py setup --url <url /v1> --tool <modelo>" -ForegroundColor Green
    }
    "aecb-secdev" {
        $secSource = Join-Path $ScriptRoot "aecb-secdev"
        if (-not (Test-Path $secSource)) {
            throw "No se encontró el addon aecb-secdev/ en $ScriptRoot."
        }
        if (-not $Destination) {
            $Destination = Join-Path $env:USERPROFILE ".gemini\config\plugins\aecb-secdev"
        }
        Write-Host "[+] Antigravity: copiando aecb-secdev a $Destination" -ForegroundColor Green
        New-Item -ItemType Directory -Force -Path $Destination | Out-Null
        Copy-Item -Path (Join-Path $secSource "*") -Destination $Destination -Recurse -Force
        Get-ChildItem -Path $Destination -Recurse -Directory -Include "__pycache__", "tests" -ErrorAction SilentlyContinue |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        if ($NoPlugin) {
            Write-Host "[i] -NoPlugin: se omite la instalación del plugin en Claude Code." -ForegroundColor Yellow
        } elseif (Get-Command claude -ErrorAction SilentlyContinue) {
            Write-Host "[+] Claude Code: registrando el marketplace aecb-secdev e instalando el plugin..." -ForegroundColor Green
            claude plugin marketplace add $secSource
            claude plugin install aecb-secdev@aecb-secdev
        } else {
            Write-Host "[!] No se encontró el CLI 'claude'. Instala el plugin manualmente con:" -ForegroundColor Yellow
            Write-Host "    claude plugin marketplace add `"$secSource`"" -ForegroundColor Yellow
            Write-Host "    claude plugin install aecb-secdev@aecb-secdev" -ForegroundColor Yellow
        }
        Write-Host "[OK] aecb-secdev listo (autónomo con coste `$0)." -ForegroundColor Green
    }
}

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host "Operación completada exitosamente." -ForegroundColor Cyan
