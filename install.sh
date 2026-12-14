#!/usr/bin/env bash
# ==============================================================================
# Anything Everything Can Believe (aecb-agy / aecb-cc / aecb-llm / aecb-secdev) Installer (POSIX LF)
# Targets: aecb-agy (agy) | aecb-cc (cc, claude) | aecb-llm (llm) | aecb-secdev (secdev)
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RAW_TARGET=""
DESTINATION=""
PROFILE="minimal"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --destination|-Destination|-d)
      if [ "$#" -lt 2 ]; then
        echo "Error: $1 requires a directory argument." >&2
        exit 2
      fi
      DESTINATION="$2"
      shift 2
      ;;
    --destination=*|-Destination=*)
      DESTINATION="${1#*=}"
      shift
      ;;
    --profile|-Profile)
      if [ "$#" -lt 2 ]; then
        echo "Error: $1 requires 'minimal' or 'full'." >&2
        exit 2
      fi
      PROFILE="$2"
      shift 2
      ;;
    --profile=*|-Profile=*)
      PROFILE="${1#*=}"
      shift
      ;;
    --no-plugin|-NoPlugin)
      AECB_NO_PLUGIN=1
      shift
      ;;
    --no-register-mcp|-NoRegisterMcp)
      AECB_NO_REGISTER_MCP=1
      shift
      ;;
    *)
      if [ -z "${RAW_TARGET}" ]; then
        RAW_TARGET="$1"
      elif [ -z "${DESTINATION}" ]; then
        DESTINATION="$1"
      fi
      shift
      ;;
  esac
done

RAW_TARGET="${RAW_TARGET:-aecb-agy}"

case "${RAW_TARGET}" in
  agy|aecb-agy) TARGET="aecb-agy" ;;
  cc|aecb-cc) TARGET="aecb-cc" ;;
  claude)
    echo "[!] Notice: target 'claude' is deprecated; migrating to 'aecb-cc'." >&2
    TARGET="aecb-cc"
    ;;
  llm|aecb-llm) TARGET="aecb-llm" ;;
  secdev|aecb-secdev) TARGET="aecb-secdev" ;;
  *)
    echo "Error: Unknown target '${RAW_TARGET}'. Use 'aecb-agy', 'aecb-cc', 'aecb-llm' or 'aecb-secdev'." >&2
    exit 1
    ;;
esac

echo "================================================================="
echo "       ANYTHING EVERYTHING CAN BELIEVE (AECB-* INSTALLER)        "
echo "================================================================="
echo "Target distribution: ${TARGET}"

case "${TARGET}" in
  aecb-cc)
    SOURCE_DIR="${SCRIPT_DIR}/aecb-cc"
    PY="$(command -v python || command -v python3)"
    echo "[+] Syncing aecb-cc mirror (skills, agents, rules, Python engines)..."
    "${PY}" "${SCRIPT_DIR}/scripts/py/sync_harness.py" --repo-root "${SCRIPT_DIR}"
    "${PY}" "${SCRIPT_DIR}/scripts/py/install_manifest.py" write --dest "${SOURCE_DIR}" --harness claude --profile full --repo-root "${SCRIPT_DIR}" || true
    if [ -d "${SOURCE_DIR}/.agents" ]; then
      rm -rf "${SOURCE_DIR}/.agents"
    fi
    if [ "${AECB_NO_PLUGIN:-0}" = "1" ]; then
      echo "[i] AECB_NO_PLUGIN=1: skipping Claude Code plugin install."
    elif command -v claude >/dev/null 2>&1; then
      echo "[+] Registering local marketplace and installing aecb-cc in Claude Code..."
      claude plugin marketplace add "${SOURCE_DIR}"
      claude plugin install aecb-cc@aecb
    else
      echo "[!] 'claude' CLI not found. Install manually with:"
      echo "    claude plugin marketplace add \"${SOURCE_DIR}\""
      echo "    claude plugin install aecb-cc@aecb"
    fi
    if [ -n "${DESTINATION}" ]; then
      echo "[+] Copying project template (CLAUDE.md + .claude/) to: ${DESTINATION}"
      mkdir -p "${DESTINATION}/.claude"
      cp -f "${SOURCE_DIR}/project-template/CLAUDE.md" "${DESTINATION}/"
      if [ -f "${SOURCE_DIR}/project-template/REVIEW.md" ] && [ ! -e "${DESTINATION}/REVIEW.md" ]; then
        cp -f "${SOURCE_DIR}/project-template/REVIEW.md" "${DESTINATION}/"
      fi
      while IFS= read -r -d '' src_file; do
        rel="${src_file#"${SOURCE_DIR}/project-template/.claude/"}"
        dst_file="${DESTINATION}/.claude/${rel}"
        if [ "${rel}" = "settings.json" ] && [ -e "${dst_file}" ]; then
          echo "[i] Preserving existing ${dst_file}"
          continue
        fi
        mkdir -p "$(dirname "${dst_file}")"
        cp -f "${src_file}" "${dst_file}"
      done < <(find "${SOURCE_DIR}/project-template/.claude" -type f -print0)
    fi
    echo "[OK] aecb-cc (Claude Code) ready."
    ;;
  aecb-agy)
    DEST="${DESTINATION:-${HOME}/.gemini/config/plugins/aecb-agy}"
    SYNC_PHASE="generic"
    if [ "${PROFILE}" = "full" ]; then
      SYNC_PHASE="all"
    fi
    echo "[+] Deploying unified aecb-agy plugin (Tier 1) to: ${DEST}"
    if [ -f "${SCRIPT_DIR}/scripts/sh/aecb-sync.sh" ]; then
      bash "${SCRIPT_DIR}/scripts/sh/aecb-sync.sh" "${SYNC_PHASE}" "${DEST}"
    else
      mkdir -p "${DEST}/skills" "${DEST}/agents" "${DEST}/rules"
      cp -f "${SCRIPT_DIR}/aecb-agy/plugin.json" "${DEST}/"
      cp -f "${SCRIPT_DIR}/rules/AGENTS.md" "${DEST}/rules/"
    fi
    echo "[OK] Unified aecb-agy plugin installed successfully."
    ;;
  aecb-llm)
    LLM_SRC="${SCRIPT_DIR}/aecb-llm"
    PY="$(command -v python || command -v python3 || true)"
    if [ -n "${PY}" ]; then
      "${PY}" "${SCRIPT_DIR}/scripts/py/sync_harness.py" --repo-root "${SCRIPT_DIR}"
    fi
    LLM_DEST="${DESTINATION:-${HOME}/.gemini/config/plugins/aecb-llm}"
    echo "[+] Antigravity: copying aecb-llm to ${LLM_DEST}"
    mkdir -p "${LLM_DEST}"
    cp -rf "${LLM_SRC}/." "${LLM_DEST}/"
    find "${LLM_DEST}" -type d \( -name "__pycache__" -o -name "tests" \) -prune -exec rm -rf {} +
    if [ -f "${LLM_DEST}/hooks.json" ]; then
      if [ -n "${PY}" ]; then
        "${PY}" -c 'import pathlib, sys; p = pathlib.Path(sys.argv[1]); p.write_text(p.read_text(encoding="utf-8").replace("${AECB_PLUGIN_ROOT}", sys.argv[2].replace("\\", "/")), encoding="utf-8")' "${LLM_DEST}/hooks.json" "${LLM_DEST}"
      else
        LLM_DEST_FWD="${LLM_DEST//\\//}"
        sed "s|\${AECB_PLUGIN_ROOT}|${LLM_DEST_FWD}|g" "${LLM_SRC}/hooks.json" > "${LLM_DEST}/hooks.json"
      fi
    fi
    if [ "${AECB_NO_REGISTER_MCP:-0}" != "1" ] && [ -n "${PY}" ]; then
      "${PY}" "${LLM_DEST}/scripts/py/aecb_llm.py" register-agy || true
    fi
    if [ "${AECB_NO_PLUGIN:-0}" = "1" ]; then
      echo "[i] AECB_NO_PLUGIN=1: skipping Claude Code plugin install."
    elif command -v claude >/dev/null 2>&1; then
      echo "[+] Claude Code: registering the aecb-llm marketplace and installing the plugin..."
      claude plugin marketplace add "${LLM_SRC}"
      claude plugin install aecb-llm@aecb-llm
    else
      echo "[!] 'claude' CLI not found. Install manually with:"
      echo "    claude plugin marketplace add \"${LLM_SRC}\""
      echo "    claude plugin install aecb-llm@aecb-llm"
    fi
    echo "[OK] aecb-llm ready. Configure it with: ${PY:-python3} ${LLM_DEST}/scripts/py/aecb_llm.py setup --url <url /v1> --tool <model>"
    ;;
  aecb-secdev)
    SEC_SRC="${SCRIPT_DIR}/aecb-secdev"
    if [ ! -d "${SEC_SRC}" ]; then
      echo "Error: aecb-secdev directory not found at ${SEC_SRC}" >&2
      exit 1
    fi
    SEC_DEST="${DESTINATION:-${HOME}/.gemini/config/plugins/aecb-secdev}"
    echo "[+] Antigravity: copying aecb-secdev to ${SEC_DEST}"
    mkdir -p "${SEC_DEST}"
    cp -rf "${SEC_SRC}/." "${SEC_DEST}/"
    find "${SEC_DEST}" -type d \( -name "__pycache__" -o -name "tests" \) -prune -exec rm -rf {} +
    if [ "${AECB_NO_PLUGIN:-0}" = "1" ]; then
      echo "[i] AECB_NO_PLUGIN=1: skipping Claude Code plugin install."
    elif command -v claude >/dev/null 2>&1; then
      echo "[+] Claude Code: registering the aecb-secdev marketplace and installing the plugin..."
      claude plugin marketplace add "${SEC_SRC}"
      claude plugin install aecb-secdev@aecb-secdev
    else
      echo "[!] 'claude' CLI not found. Install manually with:"
      echo "    claude plugin marketplace add \"${SEC_SRC}\""
      echo "    claude plugin install aecb-secdev@aecb-secdev"
    fi
    echo "[OK] aecb-secdev ready (standalone $0)."
    ;;
esac

echo "================================================================="
echo "Installation complete."
