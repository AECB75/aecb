#!/usr/bin/env sh
# Instala o desinstala los Git hooks nativos (pre-commit, commit-msg, pre-push) en la carpeta de hooks de Git (.git/hooks, common dir en worktrees o core.hooksPath)

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
# Carpeta de hooks efectiva: en un worktree .git es un fichero y los hooks viven en el
# common dir del checkout principal; también respeta core.hooksPath (#210).
GIT_HOOKS_DIR="$(git -C "$REPO_ROOT" rev-parse --git-path hooks 2>/dev/null || true)"
case "$GIT_HOOKS_DIR" in
    "") GIT_HOOKS_DIR="$REPO_ROOT/.git/hooks" ;;
    /*|[A-Za-z]:/*|[A-Za-z]:\\*) ;;
    *) GIT_HOOKS_DIR="$REPO_ROOT/$GIT_HOOKS_DIR" ;;
esac
SOURCE_HOOKS_DIR="$REPO_ROOT/scripts/py/hooks"

if [ ! -d "$GIT_HOOKS_DIR" ]; then
    echo "[ERROR] Directorio de hooks $GIT_HOOKS_DIR no encontrado (¿es $REPO_ROOT un repositorio Git?)" >&2
    exit 1
fi

HOOKS="pre-commit commit-msg pre-push"

if [ "$1" = "--uninstall" ] || [ "$1" = "-u" ]; then
    echo "[+] Desinstalando Git hooks en $GIT_HOOKS_DIR..."
    for name in $HOOKS; do
        if [ -f "$GIT_HOOKS_DIR/$name" ]; then
            rm -f "$GIT_HOOKS_DIR/$name"
            echo "  [-] Eliminado: $name"
        fi
    done
    echo "[OK] Git hooks desinstalados."
    exit 0
fi

echo "[+] Instalando Git hooks en $GIT_HOOKS_DIR..."
for name in $HOOKS; do
    src="$SOURCE_HOOKS_DIR/$name"
    dst="$GIT_HOOKS_DIR/$name"
    if [ -f "$src" ]; then
        cp -f "$src" "$dst"
        chmod +x "$dst"
        echo "  [+] Instalado y ejecutable: $name"
    fi
done

echo "[OK] Git hooks (pre-commit, commit-msg, pre-push) instalados con éxito."
exit 0
