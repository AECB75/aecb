#!/usr/bin/env bash
# ==============================================================================
# aecb-sync.sh - Sincronizador de Anything Everything Can Believe (aecb) para Linux (ADR-0001, perfiles de stack)
# Prepara la copia nueva en un directorio temporal y la aplica con install_manifest.py apply:
#   --hard     borra los ficheros que el perfil ya no trae
#   --force    pisa también los ficheros editados a mano
#   --dry-run  muestra qué cambiaría sin tocar nada
# ==============================================================================
set -euo pipefail

APPLY_FLAGS=()
PROFILE_FLAGS=()
POSITIONAL=()
for arg in "$@"; do
  case "$arg" in
    --hard|--force|--dry-run) APPLY_FLAGS+=("$arg") ;;
    --auto) PROFILE_FLAGS+=("$arg") ;;
    *) POSITIONAL+=("$arg") ;;
  esac
done
set -- ${POSITIONAL[@]+"${POSITIONAL[@]}"}

PHASE="${1:-status}"
if [ "$PHASE" = "--repo" ]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  py="$(command -v python || command -v python3)"
  # Restos de la instalación anterior en el repo: plan + confirmación antes de tocar nada.
  "$py" "$SCRIPT_DIR/../py/aecb_migrate.py" --repo "${2:?Falta la ruta del repositorio}" || {
    echo "[aecb-sync] Migración no completada: repite $py scripts/py/aecb_migrate.py --repo $2" >&2
    exit 3
  }
  exec "$py" "$SCRIPT_DIR/../py/repo_profiles.py" install ${PROFILE_FLAGS[@]+"${PROFILE_FLAGS[@]}"} --repo "$2"
fi
DEST_DIR="${2:-$HOME/.gemini/config/plugins/aecb-agy}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

if [ "$PHASE" = "status" ]; then
  TARGET_DIR="$DEST_DIR"
else
  # Copia nueva en un temporal; apply_install la lleva al destino.
  TARGET_DIR="$(mktemp -d)"
  trap 'rm -rf "$TARGET_DIR"' EXIT
fi
mkdir -p "$TARGET_DIR/skills" "$TARGET_DIR/agents" "$TARGET_DIR/rules"

apply_install() {
  # Lleva la copia nueva al destino y deja .aecb-install.json con la lista de ficheros y sus hashes.
  py="$(command -v python || command -v python3 || true)"
  if [ -z "$py" ] || [ ! -f "$REPO_ROOT/scripts/py/install_manifest.py" ]; then
    echo "[!] Python no disponible: no se puede aplicar la sincronización." >&2
    exit 1
  fi
  mkdir -p "$DEST_DIR/.data/instincts"
  "$py" "$REPO_ROOT/scripts/py/install_manifest.py" apply --stage "$TARGET_DIR" --dest "$DEST_DIR" \
    --harness agy --profile "$1" --repo-root "$REPO_ROOT" ${APPLY_FLAGS[@]+"${APPLY_FLAGS[@]}"}
}

case "$PHASE" in
  status)
    echo "=== Anything Everything Can Believe (aecb) Status ($DEST_DIR) ==="
    echo "Skills ($(find "$TARGET_DIR/skills" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l)):"
    ls -1 "$TARGET_DIR/skills" 2>/dev/null || true
    echo "Agents ($(find "$TARGET_DIR/agents" -maxdepth 1 -name '*.md' 2>/dev/null | wc -l)):"
    ls -1 "$TARGET_DIR/agents" 2>/dev/null || true
    exit 0
    ;;
  generic)
    SKILLS=(tdd-workflow search-first verification-loop security-review git-workflow conventional-commit-review docs-governance sonarqube-quality-gate todo-lifecycle safety-guard engineering-lifecycle shared-backlog agent-worktrees agent-self-evaluation devsecops-verification)
    AGENTS=(planner.md architect.md tdd-guide.md code-reviewer.md security-reviewer.md build-error-resolver.md silent-failure-hunter.md refactor-cleaner.md doc-updater.md todo-archiver.md sync-aligner.md lifecycle-coordinator.md)
    ;;
  network-infra)
    SKILLS=(docker-patterns deployment-patterns kubernetes-patterns network-config-validation network-interface-health security-scan safety-guard sre-reliability)
    AGENTS=(network-architect.md network-config-reviewer.md network-troubleshooter.md)
    ;;
  java-spring)
    SKILLS=(springboot-patterns springboot-security springboot-tdd springboot-verification java-coding-standards postgres-patterns database-migrations api-design sonarqube-quality-gate)
    AGENTS=(java-reviewer.md java-build-resolver.md database-reviewer.md)
    ;;
  angular)
    SKILLS=(angular-developer e2e-testing sonarqube-quality-gate)
    AGENTS=(typescript-reviewer.md e2e-runner.md)
    ;;
  go)
    SKILLS=(golang-patterns golang-testing docker-patterns kubernetes-patterns postgres-patterns latency-critical-systems data-throughput-accelerator benchmark-optimization-loop sonarqube-quality-gate sre-reliability)
    AGENTS=(go-reviewer.md go-build-resolver.md performance-optimizer.md database-reviewer.md)
    ;;
  python)
    SKILLS=(python-patterns python-testing benchmark-optimization-loop sonarqube-quality-gate)
    AGENTS=(python-reviewer.md performance-optimizer.md)
    ;;
  all)
    echo "[+] Sincronizando catálogo completo optimizado..."
    cp -R "$REPO_ROOT/skills/"* "$TARGET_DIR/skills/"
    cp "$REPO_ROOT/agents/"*.md "$TARGET_DIR/agents/"
    # Presupuesto 0 $: sin budget > 0 (AECB_BUDGET), las skills con cost: paid no se instalan.
    PYB="$(command -v python || command -v python3 || true)"
    if [ -n "$PYB" ] && ! "$PYB" "$REPO_ROOT/scripts/py/aecb_config.py" paid-allowed >/dev/null 2>&1; then
      for paid in $("$PYB" "$REPO_ROOT/scripts/py/aecb_config.py" paid-skills "$REPO_ROOT/skills"); do
        rm -rf "$TARGET_DIR/skills/$paid"
        echo "[-] Skill de pago omitida (presupuesto 0 \$): $paid"
      done
    fi
    echo "[OK] Catálogo completo optimizado sincronizado."
    SKILLS=()
    AGENTS=()
    ;;
  infra)
    echo "[!] La fase '$PHASE' se retiró: usa los perfiles de stack (network-infra, java-spring, angular, go, python)." >&2
    exit 1
    ;;
  *)
    echo "Uso: $0 {status|generic|network-infra|java-spring|angular|go|python|all} [target_dir]"
    echo "     $0 --repo <ruta_repo>   # instala en <repo>/.agents/ los perfiles de <repo>/.governance/aecb-profiles.json"
    echo "     $0 --repo <ruta_repo> --auto   # sin perfiles declarados, instala los que detecta por sus ficheros"
    exit 1
    ;;
esac

for s in ${SKILLS[@]+"${SKILLS[@]}"}; do
  if [ -d "$REPO_ROOT/skills/$s" ]; then
    rm -rf "$TARGET_DIR/skills/$s"
    cp -R "$REPO_ROOT/skills/$s" "$TARGET_DIR/skills/"
    echo "[+] Skill instalada ($PHASE): $s"
  fi
done

for a in ${AGENTS[@]+"${AGENTS[@]}"}; do
  if [ -f "$REPO_ROOT/agents/$a" ]; then
    cp "$REPO_ROOT/agents/$a" "$TARGET_DIR/agents/"
    echo "[+] Agente instalado ($PHASE): $a"
  fi
done

# Skills propias del adaptador de Antigravity (aecb-agy/skills): van siempre, sea cual sea el perfil.
if [ -d "$REPO_ROOT/aecb-agy/skills" ]; then
  for d in "$REPO_ROOT/aecb-agy/skills/"*/; do
    s="$(basename "$d")"
    rm -rf "$TARGET_DIR/skills/$s"
    cp -R "$d" "$TARGET_DIR/skills/$s"
    echo "[+] Skill del adaptador aecb-agy: $s"
  done
fi

if [ -d "$REPO_ROOT/rules" ]; then
  cp "$REPO_ROOT/rules/"*.md "$TARGET_DIR/rules/"
  echo "[+] Reglas sincronizadas -> $TARGET_DIR/rules/"
fi
if [ -f "$REPO_ROOT/aecb-agy/plugin.json" ]; then
  cp "$REPO_ROOT/aecb-agy/plugin.json" "$TARGET_DIR/plugin.json"
fi
if [ -d "$REPO_ROOT/aecb-agy/.claude-plugin" ]; then
  mkdir -p "$TARGET_DIR/.claude-plugin"
  cp -R "$REPO_ROOT/aecb-agy/.claude-plugin/"* "$TARGET_DIR/.claude-plugin/"
fi
if [ -f "$REPO_ROOT/aecb-agy/hooks.json" ]; then
  # Los hooks llaman a los .py del plugin con ruta absoluta (como ${CLAUDE_PLUGIN_ROOT} en aecb-cc).
  DEST_DIR_FWD="${DEST_DIR//\\//}"
  sed "s|\${AECB_PLUGIN_ROOT}|$DEST_DIR_FWD|g" "$REPO_ROOT/aecb-agy/hooks.json" > "$TARGET_DIR/hooks.json"
fi

mkdir -p "$TARGET_DIR/scripts/ps1" "$TARGET_DIR/scripts/sh" "$TARGET_DIR/scripts/py"
for ps in aecb.ps1 lint-markdown.ps1; do
  [ -f "$REPO_ROOT/scripts/ps1/$ps" ] && cp "$REPO_ROOT/scripts/ps1/$ps" "$TARGET_DIR/scripts/ps1/$ps"
done
for sh in aecb.sh lint-markdown.sh; do
  [ -f "$REPO_ROOT/scripts/sh/$sh" ] && cp "$REPO_ROOT/scripts/sh/$sh" "$TARGET_DIR/scripts/sh/$sh"
done
# Todos los motores Python (los hooks, el doctor y la fase 4 los usan desde el plugin).
cp "$REPO_ROOT/scripts/py/"*.py "$TARGET_DIR/scripts/py/"
mkdir -p "$TARGET_DIR/templates/lifecycle"
cp -R "$REPO_ROOT/doc/00-governance/templates/"* "$TARGET_DIR/templates/lifecycle/"

apply_install "$PHASE"
echo "[OK] aecb-sync terminado ($DEST_DIR)."
