#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Gestor modular de sincronización de Anything Everything Can Believe (aecb) (Two-Tier Architecture / ADR-0001).
.DESCRIPTION
    Sincroniza módulos, skills o agentes desde la raíz del repositorio
    hacia el plugin global ~/.gemini/config/plugins/aecb-agy (Nivel 1: Transversal)
    o hacia un proyecto específico (.agents/) (Nivel 2: Específico de Dominio).
.PARAMETER Phase
    Fase preconfigurada según la arquitectura en dos niveles:
      - generic    (Nivel 1 Global: 17 core skills y 12 agentes universales de ingeniería)
      - network-infra (Perfil de stack: Docker, K8s, Redes, Seguridad)
      - java-spring   (Perfil de stack: Java 25 / Spring Boot 4, Postgres)
      - angular       (Perfil de stack: Angular 21 / TypeScript, E2E)
      - go            (Perfil de stack: Go, Docker, K8s, Latencia, Postgres)
      - python        (Perfil de stack: Python CLI, Testing, Benchmarking)
      - all        (Catálogo completo optimizado)
      - status     (Muestra el estado actual del plugin o proyecto destino)
.PARAMETER Repo
    Ruta a un repositorio consumidor. Instala en <Repo>\.agents\ los perfiles declarados por el propio repo
    en <Repo>\.governance\aecb-profiles.json (delegando en scripts/py/repo_profiles.py). Sin -Repo se
    actualiza el plugin global aecb. El plugin nunca conoce nombres de proyectos consumidores.
.PARAMETER Auto
    Con -Repo y sin <Repo>\.governance\aecb-profiles.json, instala los perfiles que detecta por los ficheros
    del repo (pom.xml, go.mod, angular.json...). La declaración siempre manda; no escribe en .governance.
.PARAMETER Destination
    Directorio destino del plugin global aecb-agy (por defecto ~/.gemini/config/plugins/aecb-agy).
.PARAMETER Clean
    Si se especifica, limpia previamente las carpetas skills/ y agents/ del destino antes de sincronizar.
.PARAMETER Hard
    Sincronización dura: borra los ficheros que el perfil ya no trae (según .aecb-install.json).
.PARAMETER Force
    Pisa también los ficheros del plugin editados a mano (por defecto se avisa y no se tocan).
.PARAMETER DryRun
    Muestra qué cambiaría sin tocar nada.
.EXAMPLE
    pwsh -File scripts/ps1/aecb-sync.ps1 -Phase generic -Clean
.EXAMPLE
    pwsh -File scripts/ps1/aecb-sync.ps1 -Repo C:\Ruta\A\MiRepo
.EXAMPLE
    pwsh -File scripts/ps1/aecb-sync.ps1 -Repo C:\Ruta\A\MiRepo -Auto
#>
param(
    [ValidateSet("generic", "network-infra", "java-spring", "angular", "go", "python", "all", "status")]
    [string]$Phase = "status",
    [string]$Repo = "",
    [string]$Destination = "",
    [switch]$Auto,
    [switch]$Clean,
    [switch]$Hard,
    [switch]$Force,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$DestDir = if ($Destination) { $Destination } else { Join-Path $HOME ".gemini\config\plugins\aecb-agy" }
# La copia nueva se prepara en un temporal; Complete-Install la aplica en $DestDir (install_manifest.py apply).
$GlobalPluginDir = $DestDir

$SkillsSource = Join-Path $RepoRoot "skills"
$AgentsSource = Join-Path $RepoRoot "agents"

$PhaseConfig = @{
    "generic" = @{
        Skills = @(
            "tdd-workflow", "search-first", "verification-loop",
            "security-review", "git-workflow", "conventional-commit-review",
            "docs-governance", "sonarqube-quality-gate", "todo-lifecycle",
            "safety-guard", "engineering-lifecycle", "shared-backlog", "agent-worktrees",
            "agent-self-evaluation", "devsecops-verification"
        )
        Agents = @(
            "planner.md", "architect.md", "tdd-guide.md", "code-reviewer.md",
            "security-reviewer.md", "build-error-resolver.md", "silent-failure-hunter.md",
            "refactor-cleaner.md", "doc-updater.md", "todo-archiver.md",
            "sync-aligner.md", "lifecycle-coordinator.md"
        )
    }
    "network-infra" = @{
        Skills = @(
            "docker-patterns", "deployment-patterns", "kubernetes-patterns",
            "network-config-validation",
            "network-interface-health", "security-scan", "safety-guard", "sre-reliability"
        )
        Agents = @(
            "network-architect.md", "network-config-reviewer.md",
            "network-troubleshooter.md"
        )
    }
    "java-spring" = @{
        Skills = @(
            "springboot-patterns", "springboot-security", "springboot-tdd",
            "springboot-verification", "java-coding-standards", "postgres-patterns",
            "database-migrations", "api-design", "sonarqube-quality-gate"
        )
        Agents = @(
            "java-reviewer.md", "java-build-resolver.md", "database-reviewer.md"
        )
    }
    "angular" = @{
        Skills = @(
            "angular-developer", "e2e-testing", "sonarqube-quality-gate"
        )
        Agents = @(
            "typescript-reviewer.md", "e2e-runner.md"
        )
    }
    "go" = @{
        Skills = @(
            "golang-patterns", "golang-testing", "docker-patterns",
            "kubernetes-patterns", "postgres-patterns", "latency-critical-systems",
            "data-throughput-accelerator", "benchmark-optimization-loop",
            "sonarqube-quality-gate", "sre-reliability"
        )
        Agents = @(
            "go-reviewer.md", "go-build-resolver.md", "performance-optimizer.md",
            "database-reviewer.md"
        )
    }
    "python" = @{
        Skills = @(
            "python-patterns", "python-testing", "benchmark-optimization-loop",
            "sonarqube-quality-gate"
        )
        Agents = @(
            "python-reviewer.md", "performance-optimizer.md"
        )
    }
}


function Resolve-Python {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) { $cmd = Get-Command python3 -ErrorAction SilentlyContinue }
    return $cmd
}


function Complete-Install {
    # Lleva la copia nueva al destino y deja .aecb-install.json con la lista de ficheros y sus hashes.
    param([string]$InstalledPhase)
    $manifestScript = Join-Path $RepoRoot "scripts/py/install_manifest.py"
    $py = Resolve-Python
    if (-not $py) { throw "Python es necesario para aplicar la sincronización." }
    New-Item -ItemType Directory -Force -Path (Join-Path $DestDir ".data/instincts") | Out-Null
    $applyArgs = @("apply", "--stage", $GlobalPluginDir, "--dest", $DestDir, "--harness", "agy", "--profile", $InstalledPhase, "--repo-root", $RepoRoot)
    if ($Hard) { $applyArgs += "--hard" }
    if ($Force) { $applyArgs += "--force" }
    if ($DryRun) { $applyArgs += "--dry-run" }
    try {
        & $py.Source $manifestScript @applyArgs
        if ($LASTEXITCODE -ne 0) { throw "install_manifest.py apply falló ($LASTEXITCODE)." }
    } finally {
        Remove-Item -Path $GlobalPluginDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

if ($Repo) {
    $repoProfiles = Join-Path $RepoRoot "scripts\py\repo_profiles.py"
    $py = Resolve-Python
    if (-not $py) { throw "Python es necesario para -Repo." }
    # Con -Repo y sin -Phase se instala (como aecb-sync.sh --repo); "status" solo si se pide explícitamente.
    $phaseGiven = $PSBoundParameters.ContainsKey("Phase")
    $action = if ($phaseGiven -and $Phase -eq "status") { "status" } else { "install" }
    if ($action -eq "install") {
        # Restos de la instalación anterior en el repo: plan + confirmación antes de tocar nada.
        & $py.Source (Join-Path $RepoRoot "scripts\py\aecb_migrate.py") --repo $Repo
        if ($LASTEXITCODE -ne 0) { throw "Migración no completada ($LASTEXITCODE): repite python scripts/py/aecb_migrate.py --repo $Repo" }
    }
    $profileArgs = @($action)
    if ($Auto -and $action -eq "install") { $profileArgs += "--auto" }
    & $py.Source $repoProfiles @profileArgs --repo $Repo
    exit $LASTEXITCODE
}

if ($Phase -eq "status") {
    $targetInfo = $GlobalPluginDir
    Write-Host "=== Estado de Anything Everything Can Believe (aecb) ($targetInfo) ===" -ForegroundColor Cyan
    if (Test-Path "$targetInfo\skills") {
        $skills = @(Get-ChildItem "$targetInfo\skills" -Directory | Select-Object -ExpandProperty Name)
        Write-Host "Skills activas ($($skills.Count)): $($skills -join ', ')" -ForegroundColor Green
    } else {
        Write-Host "Skills activas (0)" -ForegroundColor Gray
    }
    if (Test-Path "$targetInfo\agents") {
        $agents = @(Get-ChildItem "$targetInfo\agents" -File -Filter "*.md" | Select-Object -ExpandProperty Name)
        Write-Host "Agentes activos ($($agents.Count)): $($agents -join ', ')" -ForegroundColor Yellow
    } else {
        Write-Host "Agentes activos (0)" -ForegroundColor Gray
    }
    exit 0
}

if ($Clean -and -not $DryRun) {
    Write-Host "[+] Limpiando directorio destino: $DestDir" -ForegroundColor Cyan
    foreach ($sub in @("skills", "agents", "rules")) {
        $old = Join-Path $DestDir $sub
        if (Test-Path $old) { Remove-Item -Path $old -Recurse -Force }
    }
}
$GlobalPluginDir = Join-Path ([System.IO.Path]::GetTempPath()) ("aecb-sync-" + [guid]::NewGuid().ToString("N"))
$destRoot = $GlobalPluginDir
New-Item -ItemType Directory -Force -Path "$destRoot\skills" | Out-Null
New-Item -ItemType Directory -Force -Path "$destRoot\agents" | Out-Null

New-Item -ItemType Directory -Force -Path "$GlobalPluginDir\rules" | Out-Null
$rulesSrc = Join-Path $RepoRoot "rules"
if (Test-Path $rulesSrc) {
    Copy-Item -Path (Join-Path $rulesSrc "*.md") -Destination "$GlobalPluginDir\rules\" -Force
    Write-Host "[+] Reglas globales sincronizadas -> $GlobalPluginDir\rules\" -ForegroundColor Cyan
}
$pluginJsonSrc = Join-Path $RepoRoot "aecb-agy\plugin.json"
if (Test-Path $pluginJsonSrc) {
    Copy-Item -Path $pluginJsonSrc -Destination "$GlobalPluginDir\plugin.json" -Force
}
$pluginMetaSrc = Join-Path $RepoRoot "aecb-agy\.claude-plugin"
if (Test-Path $pluginMetaSrc) {
    New-Item -ItemType Directory -Force -Path "$GlobalPluginDir\.claude-plugin" | Out-Null
    Copy-Item -Path (Join-Path $pluginMetaSrc "*") -Destination "$GlobalPluginDir\.claude-plugin\" -Recurse -Force
}
$hooksJsonSrc = Join-Path $RepoRoot "aecb-agy\hooks.json"
if (Test-Path $hooksJsonSrc) {
    # Los hooks llaman a los .py del plugin con ruta absoluta (como ${CLAUDE_PLUGIN_ROOT} en aecb-cc).
    $pluginRootFwd = $DestDir -replace '\\', '/'
    $hooksText = (Get-Content -Raw -Encoding utf8 $hooksJsonSrc).Replace('${AECB_PLUGIN_ROOT}', $pluginRootFwd)
    [System.IO.File]::WriteAllText((Join-Path $GlobalPluginDir "hooks.json"), $hooksText, [System.Text.UTF8Encoding]::new($false))
}

# Skills propias del adaptador de Antigravity (aecb-agy\skills): van siempre, sea cual sea el perfil.
$adapterSkills = Join-Path $RepoRoot "aecb-agy\skills"
if (Test-Path $adapterSkills) {
    foreach ($dir in Get-ChildItem $adapterSkills -Directory) {
        $dst = Join-Path "$destRoot\skills" $dir.Name
        if (Test-Path $dst) { Remove-Item -Path $dst -Recurse -Force }
        Copy-Item -Path $dir.FullName -Destination $dst -Recurse -Force
        Write-Host "[+] Skill del adaptador aecb-agy: $($dir.Name)" -ForegroundColor Green
    }
}

New-Item -ItemType Directory -Force -Path "$GlobalPluginDir\scripts\ps1" | Out-Null
New-Item -ItemType Directory -Force -Path "$GlobalPluginDir\scripts\sh" | Out-Null
New-Item -ItemType Directory -Force -Path "$GlobalPluginDir\scripts\py" | Out-Null
foreach ($ps in @("aecb.ps1", "lint-markdown.ps1")) {
    $srcPs = Join-Path $RepoRoot "scripts\ps1\$ps"
    if (Test-Path $srcPs) { Copy-Item -Path $srcPs -Destination "$GlobalPluginDir\scripts\ps1\$ps" -Force }
}
foreach ($sh in @("aecb.sh", "lint-markdown.sh")) {
    $srcSh = Join-Path $RepoRoot "scripts\sh\$sh"
    if (Test-Path $srcSh) { Copy-Item -Path $srcSh -Destination "$GlobalPluginDir\scripts\sh\$sh" -Force }
}
# Todos los motores Python (los hooks, el doctor y la fase 4 los usan desde el plugin).
Copy-Item -Path (Join-Path $RepoRoot "scripts\py\*.py") -Destination "$GlobalPluginDir\scripts\py\" -Force
New-Item -ItemType Directory -Force -Path "$GlobalPluginDir\templates\lifecycle" | Out-Null
Copy-Item -Path (Join-Path $RepoRoot "doc\00-governance\templates\*") -Destination "$GlobalPluginDir\templates\lifecycle\" -Recurse -Force

if ($Phase -eq "all") {
    Write-Host "[+] Sincronizando catálogo completo optimizado..." -ForegroundColor Cyan
    Copy-Item -Path (Join-Path $SkillsSource "*") -Destination (Join-Path $destRoot "skills") -Recurse -Force
    Copy-Item -Path (Join-Path $AgentsSource "*.md") -Destination (Join-Path $destRoot "agents") -Force
    # Presupuesto 0 $: sin budget > 0 (AECB_BUDGET), las skills con cost: paid no se instalan.
    $configPy = Join-Path $RepoRoot "scripts\py\aecb_config.py"
    $pyAll = Resolve-Python
    if ($pyAll) {
        & $pyAll.Source $configPy paid-allowed *> $null
        if ($LASTEXITCODE -ne 0) {
            foreach ($paid in (& $pyAll.Source $configPy paid-skills $SkillsSource)) {
                if ($paid) {
                    Remove-Item -Path (Join-Path (Join-Path $destRoot "skills") $paid) -Recurse -Force -ErrorAction SilentlyContinue
                    Write-Host "[-] Skill de pago omitida (presupuesto 0 `$): $paid" -ForegroundColor Yellow
                }
            }
        }
    }
    Complete-Install -InstalledPhase $Phase
    Write-Host "[OK] Catálogo completo optimizado sincronizado en $DestDir." -ForegroundColor Green
    exit 0
}

$cfg = $PhaseConfig[$Phase]
foreach ($s in $cfg.Skills) {
    $src = Join-Path $SkillsSource $s
    $dst = Join-Path "$destRoot\skills" $s
    if (Test-Path $src) {
        if (Test-Path $dst) { Remove-Item -Path $dst -Recurse -Force }
        Copy-Item -Path $src -Destination $dst -Recurse -Force
        Write-Host "[+] Skill instalada ($Phase): $s" -ForegroundColor Green
    }
}

foreach ($a in $cfg.Agents) {
    $src = Join-Path $AgentsSource $a
    $dst = Join-Path "$destRoot\agents" $a
    if (Test-Path $src) {
        Copy-Item -Path $src -Destination $dst -Force
        Write-Host "[+] Agente instalado ($Phase): $a" -ForegroundColor Green
    }
}

Complete-Install -InstalledPhase $Phase
Write-Host "[OK] aecb-sync terminado para la fase '$Phase' ($DestDir)." -ForegroundColor Green
