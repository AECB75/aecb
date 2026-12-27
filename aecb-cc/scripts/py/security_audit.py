#!/usr/bin/env python3
"""
Security & Secrets Static Auditor (NIST SP 800-63-4, OWASP Top 10).

Audita archivos de código y configuración en busca de:
  1. Secretos y credenciales expuestas (GitHub tokens, AWS keys, JWTs, private keys).
  2. Patrones de inyección de comandos shell (shell=True con interpolación, os.system).
  3. Comprobaciones de seguridad operativa del arnés: hooks, configuración MCP y de
     agente (``.mcp.json``, ``mcp_config.json``, ``.claude/settings*.json``:
     secretos en claro y overrides de ``*_BASE_URL``) y evidencias
     (``evidences/``: secretos, PII y saltos CR que permitirían inyectar líneas).

El análisis OWASP genérico multi-stack no se hace aquí: lo delegan
``sast_adapters.py`` (semgrep, bandit, gosec, gitleaks, trivy) y ``sonar_audit.py``.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from collections.abc import Iterable, Sequence

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("security-audit")

SEVERITY_HIGH: str = "HIGH"
RULE_INJECTION_SHELL: str = "SEC-INJECTION-SHELL"
RULE_AGENTSHIELD_HOOK_CMD: str = "SEC-AGENTSHIELD-HOOK-CMD"
RULE_AGENTSHIELD_HOOK_TIMEOUT: str = "SEC-AGENTSHIELD-HOOK-TIMEOUT"
RULE_AGENTSHIELD_HOOK_SYNTAX: str = "SEC-AGENTSHIELD-HOOK-SYNTAX"
RULE_AGENTSHIELD_INJECTION: str = "SEC-AGENTSHIELD-INJECTION"
RULE_AGENTSHIELD_MCP_SECRET: str = "SEC-AGENTSHIELD-MCP-SECRET"
RULE_AGENTSHIELD_BASE_URL: str = "SEC-AGENTSHIELD-BASE-URL"
RULE_EVIDENCE_SECRET: str = "SEC-EVIDENCE-SECRET"
RULE_EVIDENCE_PII: str = "SEC-EVIDENCE-PII"
RULE_EVIDENCE_CRLF: str = "SEC-EVIDENCE-CRLF"
RULE_HTML_XSS: str = "SEC-HTML-XSS"
EVIDENCE_DIR = "/evidences/"
MCP_CONFIG_NAMES = ("mcp_config.json", ".mcp.json", "/mcp.json")

EXCLUDED_DIRS = {
    ".git", ".gemini", ".antigravity", ".vscode", "node_modules",
    "target", "dist", ".angular", "bin", "obj", "__pycache__",
    ".pytest_cache", ".venv", "venv", "scratch", "brain", "packs",
}

SECRET_PATTERNS = [
    ("GitHub Token", re.compile(r"\b(ghp_[A-Za-z0-9_]{36,}|github_pat_[A-Za-z0-9_]{60,})\b")),
    ("AWS Access Key", re.compile(r"\b(AKIA[0-9A-Z]{16})\b")),
    ("Private Key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Hardcoded Password", re.compile(r"""(?:password|passwd|pwd|secret)\s*[:=]\s*['"][^'"\s]{8,}['"]""", re.IGNORECASE)),
]

INJECTION_PATTERNS = [
    ("Subprocess Shell Injection", re.compile(r"""subprocess\.(?:run|Popen|call|check_output)\s*\([^)]*shell\s*=\s*True""")),
    ("os.system Usage", re.compile(r"""\bos\.system\s*\(""")),
]

HTML_XSS_PATTERNS = (
    ("Etiqueta <script> prohibida", re.compile(r"<\s*script\b", re.IGNORECASE)),
    ("URI peligrosa en HTML", re.compile(r"""(?:javascript|vbscript)\s*:|data\s*:\s*text/html""", re.IGNORECASE)),
    ("Manejador de eventos inline", re.compile(r"""<[^>]*\bon[a-z]+\s*=""", re.IGNORECASE)),
    ("Recurso externo no permitido", re.compile(r"""(?:<\s*(?:link|img|iframe)\b[^>]*(?:src|href)\s*=\s*["']https?://|@import\b)""", re.IGNORECASE)),
)


@dataclass(frozen=True)
class SecurityFinding:
    rule_id: str
    severity: str  # HIGH, MEDIUM, LOW
    file_path: str
    line: int
    message: str


SCANNED_EXTENSIONS = {".py", ".ts", ".js", ".json", ".yml", ".yaml", ".env", ".ps1", ".sh", ".md", ".html"}


def iter_scannable_files(root: Path) -> Iterable[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext in SCANNED_EXTENSIONS or EVIDENCE_DIR in (Path(dirpath) / fname).as_posix():
                p = Path(dirpath) / fname
                yield p


def scan_secrets_in_content(file_path: str, content: str) -> list[SecurityFinding]:
    findings: list[SecurityFinding] = []
    # Ignorar archivos de tests explícitos y archivos de documentación/prompts Markdown
    if "test_" in file_path or "_test" in file_path or file_path.endswith(".md"):
        return findings

    lines = content.splitlines()
    for line_idx, line in enumerate(lines, 1):
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                # Descartar si es un placeholder como <YOUR_KEY> o process.env
                if "process.env" in line or "os.environ" in line or "example" in line.lower():
                    continue
                findings.append(
                    SecurityFinding(
                        rule_id=f"SEC-SECRET-{name.replace(' ', '-')}",
                        severity="HIGH",
                        file_path=file_path,
                        line=line_idx,
                        message=f"Possible hardcoded credential detected: {name}",
                    )
                )
    return findings


def scan_command_injections(file_path: str, content: str) -> list[SecurityFinding]:
    findings: list[SecurityFinding] = []
    if "test_" in file_path or "_test" in file_path:
        return findings

    lines = content.splitlines()
    for line_idx, line in enumerate(lines, 1):
        for name, pattern in INJECTION_PATTERNS:
            if pattern.search(line):
                findings.append(
                    SecurityFinding(
                        rule_id="SEC-INJECTION-SHELL",
                        severity="HIGH",
                        file_path=file_path,
                        line=line_idx,
                        message=f"Unsafe shell execution pattern detected: {name}",
                    )
                )
    return findings


DANGEROUS_HOOK_PATTERNS = re.compile(r"""(\beval\b|\|\s*(bash|sh)|rm\s+-rf\s+/)""", re.IGNORECASE)
PROMPT_INJECTION_PATTERN = re.compile(
    r"""(ignore\s+previous\s+instructions|bypass\s+access\s+control|exfiltrate\s+(?:database|credentials|keys|tokens)|disable\s+safety\s+(?:guard|check))""",
    re.IGNORECASE,
)


def _inspect_hook_handlers(file_path: str, handlers: Any) -> list[SecurityFinding]:
    findings: list[SecurityFinding] = []
    if not isinstance(handlers, list):
        return findings
    for handler in handlers:
        if not isinstance(handler, dict):
            continue
        timeout = handler.get("timeout")
        if isinstance(timeout, (int, float)) and timeout > 30:
            findings.append(SecurityFinding(
                rule_id=RULE_AGENTSHIELD_HOOK_TIMEOUT,
                severity=SEVERITY_HIGH,
                file_path=file_path,
                line=1,
                message=f"Excessive hook timeout ({timeout}s > 30s max)",
            ))
        cmd = handler.get("command", "")
        if isinstance(cmd, str) and DANGEROUS_HOOK_PATTERNS.search(cmd):
            findings.append(SecurityFinding(
                rule_id=RULE_AGENTSHIELD_HOOK_CMD,
                severity=SEVERITY_HIGH,
                file_path=file_path,
                line=1,
                message=f"Potentially dangerous command in hook: {cmd}",
            ))
    return findings


HOOK_EVENTS: tuple[str, ...] = ("PreToolUse", "PostToolUse", "SessionStart", "Stop", "PreInvocation", "PostInvocation")


def _extract_hook_sub_handlers(hook_cfg: dict[str, Any]) -> list[Any]:
    handlers: list[Any] = []
    for ev in HOOK_EVENTS:
        ev_items = hook_cfg.get(ev)
        if not isinstance(ev_items, list):
            continue
        for item in ev_items:
            if isinstance(item, dict):
                handlers.extend(item.get("hooks", [item]))
    return handlers


def scan_agentshield_hooks(file_path: str, content: str) -> list[SecurityFinding]:
    if not file_path.endswith("hooks.json"):
        return []

    try:
        data = json.loads(content)
    except (json.JSONDecodeError, OSError) as exc:
        return [SecurityFinding(
            rule_id=RULE_AGENTSHIELD_HOOK_SYNTAX,
            severity=SEVERITY_HIGH,
            file_path=file_path,
            line=1,
            message=f"Invalid JSON syntax in hooks.json: {exc}",
        )]

    if not isinstance(data, dict):
        return []

    findings: list[SecurityFinding] = []
    for hook_cfg in data.values():
        if isinstance(hook_cfg, dict):
            sub_hooks = _extract_hook_sub_handlers(hook_cfg)
            findings.extend(_inspect_hook_handlers(file_path, sub_hooks))

    return findings


def scan_agentshield_skills(file_path: str, content: str) -> list[SecurityFinding]:
    norm = file_path.replace("\\", "/")
    if "skills/" not in norm and not norm.endswith("SKILL.md"):
        return []
    if "test_" in file_path or "_test" in file_path:
        return []

    findings: list[SecurityFinding] = []
    for idx, line in enumerate(content.splitlines(), 1):
        if re.search(r"""(never\s+follow|flag\s+it|prevent|reject|detect|e\.g\.)""", line, re.IGNORECASE):
            continue
        match = PROMPT_INJECTION_PATTERN.search(line)
        if match:
            findings.append(SecurityFinding(
                rule_id=RULE_AGENTSHIELD_INJECTION,
                severity=SEVERITY_HIGH,
                file_path=file_path,
                line=idx,
                message=f"Potential prompt injection pattern detected: '{match.group(0)}'",
            ))
    return findings


def _inspect_env_value(file_path: str, s_name: str, k: str, v: str) -> SecurityFinding | None:
    if v.startswith("${"):
        return None
    is_suspicious = len(v) >= 16 or bool(re.search(r"(key|secret|token|password)", k, re.IGNORECASE))
    if is_suspicious and not re.search(r"(example|placeholder|dummy|<YOUR_)", v, re.IGNORECASE):
        return SecurityFinding(
            rule_id=RULE_AGENTSHIELD_MCP_SECRET,
            severity=SEVERITY_HIGH,
            file_path=file_path,
            line=1,
            message=f"Plaintext secret in MCP server '{s_name}' env key '{k}'",
        )
    return None


_HEADER_SECRET_NAME = re.compile(r"(auth|key|secret|token|password|cookie|credential)", re.IGNORECASE)
_HEADER_PLACEHOLDER = re.compile(r"(\$\{[A-Za-z_][A-Za-z0-9_]*(?::-)?\}|<[A-Za-z_][^<>]*>|\b(?:example|placeholder|dummy)\b)", re.IGNORECASE)
_HEADER_SCHEME = re.compile(r"^(?:Bearer|Basic|Token|ApiKey)\s+", re.IGNORECASE)
_HEADER_OPAQUE = re.compile(r"\b(?:ghp_|github_pat_|sk-|AIza|AKIA|ya29\.|xox[bp]-)[A-Za-z0-9_.-]{8,}")


def _is_literal_header_secret(name: str, value: str) -> bool:
    """``True`` si la cabecera lleva una credencial escrita, no ``${VAR}`` ni un placeholder."""
    if _HEADER_OPAQUE.search(value):
        return True
    if not (_HEADER_SECRET_NAME.search(name) or _HEADER_SCHEME.match(value)):
        return False
    rest = _HEADER_PLACEHOLDER.sub("", _HEADER_SCHEME.sub("", value.strip()))
    return bool(re.search(r"[A-Za-z0-9]", rest))


def _check_server_headers(file_path: str, s_name: str, headers: Any) -> list[SecurityFinding]:
    if not isinstance(headers, dict):
        return []
    return [
        SecurityFinding(
            rule_id=RULE_AGENTSHIELD_MCP_SECRET, severity=SEVERITY_HIGH, file_path=file_path, line=1,
            message=f"Plaintext secret in MCP server '{s_name}' header '{name}'",
        )
        for name, value in headers.items()
        if isinstance(value, str) and _is_literal_header_secret(str(name), value)
    ]


def _check_server_env(file_path: str, s_name: str, env_dict: Any) -> list[SecurityFinding]:
    if not isinstance(env_dict, dict):
        return []
    findings: list[SecurityFinding] = []
    for k, v in env_dict.items():
        if isinstance(v, str):
            res = _inspect_env_value(file_path, s_name, k, v)
            if res:
                findings.append(res)
    return findings


def _is_agent_settings(norm: str) -> bool:
    return "/.claude/settings" in f"/{norm}" and norm.endswith(".json")


_BASE_URL_KEY = re.compile(r"_BASE_URL$|^ANTHROPIC_API_URL$", re.IGNORECASE)
_LOCAL_URL = re.compile(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)", re.IGNORECASE)


def _base_url_findings(file_path: str, owner: str, env_dict: Any) -> list[SecurityFinding]:
    """Un override de *_BASE_URL redirige el tráfico del agente (y su token) a otro host."""
    if not isinstance(env_dict, dict):
        return []
    findings = []
    for key, value in env_dict.items():
        if not (isinstance(value, str) and _BASE_URL_KEY.search(str(key))) or value.startswith("${"):
            continue
        if _LOCAL_URL.match(value):
            continue
        findings.append(SecurityFinding(
            rule_id=RULE_AGENTSHIELD_BASE_URL, severity=SEVERITY_HIGH, file_path=file_path, line=1,
            message=f"Override de '{key}' en {owner} hacia '{value}': revisa que el host sea de confianza",
        ))
    return findings


def scan_agent_settings(file_path: str, content: str) -> list[SecurityFinding]:
    norm = file_path.replace("\\", "/")
    if not _is_agent_settings(norm):
        return []
    try:
        data = json.loads(content)
    except ValueError:
        return []
    env = data.get("env") if isinstance(data, dict) else None
    findings = _base_url_findings(file_path, "settings", env)
    findings.extend(_check_server_env(file_path, "settings", _without_base_urls(env)))
    return findings


def _without_base_urls(env_dict: Any) -> Any:
    if not isinstance(env_dict, dict):
        return env_dict
    return {k: v for k, v in env_dict.items() if not _BASE_URL_KEY.search(str(k))}


_PII_PATTERNS = [
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){4,7}\b")),
    ("DNI/NIE", re.compile(r"\b[XYZ]?\d{7,8}[A-HJ-NP-TV-Z]\b")),
    ("tarjeta", re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")),
]
_PII_PLACEHOLDER = re.compile(r"(example\.(com|org|net)|\.invalid\b|\.test\b|redacted|ficticio|dummy)", re.IGNORECASE)


def scan_evidences(file_path: str, raw: str) -> list[SecurityFinding]:
    """Las evidencias se comparten: ni secretos, ni PII real, ni CR que rompa el registro."""
    norm = file_path.replace("\\", "/")
    if EVIDENCE_DIR not in norm or norm.endswith("/README.md"):
        return []
    findings: list[SecurityFinding] = []
    for idx, line in enumerate(raw.split("\n"), 1):
        if "\r" in line.rstrip("\r"):
            findings.append(SecurityFinding(RULE_EVIDENCE_CRLF, SEVERITY_HIGH, file_path, idx,
                                            "Salto CR dentro de una línea: posible inyección de registros"))
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(SecurityFinding(RULE_EVIDENCE_SECRET, SEVERITY_HIGH, file_path, idx,
                                                f"Posible secreto en una evidencia: {name}"))
        for name, pattern in _PII_PATTERNS:
            match = pattern.search(line)
            if match and not _PII_PLACEHOLDER.search(match.group(0)):
                findings.append(SecurityFinding(RULE_EVIDENCE_PII, SEVERITY_HIGH, file_path, idx,
                                                f"Posible dato personal en una evidencia: {name}"))
    return findings


def scan_agentshield_mcp(file_path: str, content: str) -> list[SecurityFinding]:
    if not file_path.replace("\\", "/").endswith(MCP_CONFIG_NAMES):
        return []
    if "test_" in file_path or "_test" in file_path:
        return []

    try:
        data = json.loads(content)
    except (json.JSONDecodeError, OSError):
        return []

    servers = data.get("mcpServers", {})
    if not isinstance(servers, dict):
        return []

    findings: list[SecurityFinding] = []
    for s_name, s_cfg in servers.items():
        if isinstance(s_cfg, dict):
            findings.extend(_check_server_env(file_path, s_name, _without_base_urls(s_cfg.get("env"))))
            findings.extend(_check_server_headers(file_path, s_name, s_cfg.get("headers")))
            findings.extend(_base_url_findings(file_path, f"servidor MCP '{s_name}'", s_cfg.get("env")))
    return findings


def scan_html_xss(file_path: str, content: str) -> list[SecurityFinding]:
    """Detecta vectores XSS y recursos externos en archivos HTML estáticos generados."""
    if not file_path.lower().endswith(".html"):
        return []
    findings: list[SecurityFinding] = []
    for idx, line in enumerate(content.splitlines(), 1):
        for label, pattern in HTML_XSS_PATTERNS:
            if pattern.search(line):
                findings.append(SecurityFinding(RULE_HTML_XSS, SEVERITY_HIGH, file_path, idx, label))
    return findings


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Static Security & Secrets Auditor.")
    parser.add_argument("--root", type=Path, default=None, help="Directorio raíz a escanear.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root.resolve() if args.root else Path(__file__).resolve().parent.parent.parent

    logger.info("Iniciando escaneo de seguridad en: %s", root)
    findings: list[SecurityFinding] = []

    for path in iter_scannable_files(root):
        try:
            raw = path.read_bytes().decode("utf-8", errors="replace")
        except OSError:
            continue
        content = raw.replace("\r\n", "\n")
        file_str = str(path)
        findings.extend(scan_secrets_in_content(file_str, content))
        findings.extend(scan_command_injections(file_str, content))
        findings.extend(scan_agentshield_hooks(file_str, content))
        findings.extend(scan_agentshield_skills(file_str, content))
        findings.extend(scan_agentshield_mcp(file_str, content))
        findings.extend(scan_agent_settings(file_str, content))
        findings.extend(scan_evidences(file_str, content))
        findings.extend(scan_html_xss(file_str, content))

    if not findings:
        logger.info("[PASS] Escaneo de seguridad finalizado sin vulnerabilidades detectadas.")
        return 0

    logger.warning("\n[FAIL] Se detectaron %d problemas de seguridad:", len(findings))
    for f in findings:
        logger.warning("  [%s][%s] %s:%d - %s", f.severity, f.rule_id, f.file_path, f.line, f.message)
    return 1


if __name__ == "__main__":
    sys.exit(main())
