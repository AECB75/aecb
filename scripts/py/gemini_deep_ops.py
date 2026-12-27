#!/usr/bin/env python3
"""
Análisis de logs grandes y secciones de Post-Mortem 5W (stdlib pura).

Usa una heurística y, si el addon llm está activo, el modelo local. Nunca llama a una API de pago.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from collections.abc import Sequence

logger: logging.Logger = logging.getLogger("gemini-deep-ops")

KEY_LOCAL_LLM: str = "local_llm"


@dataclass(frozen=True)
class DeepOpsReport:
    is_success: bool
    summary: str
    severity: str
    recommendations: tuple[str, ...]
    raw_details: str = ""


def get_ops_status() -> dict[str, Any]:
    """Dice si el addon del modelo local está instalado; sin él solo queda la heurística."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import aecb_llm_locate as locate  # noqa: PLC0415

        return {KEY_LOCAL_LLM: locate.find() is not None}
    except Exception:  # noqa: BLE001 - el modelo local es opcional
        return {KEY_LOCAL_LLM: False}


def _heuristic_log_analysis(content: str) -> DeepOpsReport:
    """Análisis heurístico sin modelo, siempre disponible."""
    severity = "INFO"
    recommendations: list[str] = []
    summary_items: list[str] = []

    oom_match = re.search(r"(OutOfMemoryError|OOMKilled|exit code 137)", content, re.IGNORECASE)
    if oom_match:
        severity = "CRITICAL"
        summary_items.append(f"Detección de fallo por agotamiento de memoria ({oom_match.group(0)} / Error 137).")
        recommendations.append("Ajustar GOMEMLIMIT=80% en servicios Go o -XX:MaxRAMPercentage=75 en JVM.")
        recommendations.append("Revisar límites de memoria en docker-compose y verificar fugas en buffers de streaming.")

    if re.search(r"(Deadlock|LockTimeoutException|canceling statement due to lock timeout)", content, re.IGNORECASE):
        severity = "HIGH" if severity != "CRITICAL" else severity
        summary_items.append("Detección de contención de bloqueos en base de datos PostgreSQL LTS.")
        recommendations.append("Asegurar migraciones DDL con CREATE INDEX CONCURRENTLY y evitar bloqueos ACCESS EXCLUSIVE.")

    if re.search(r"(ConnectionRefusedError|timeout|504 Gateway Time-out)", content, re.IGNORECASE):
        severity = "MEDIUM" if severity == "INFO" else severity
        summary_items.append("Anomalía de conectividad o saturación de red/ingress.")
        recommendations.append("Verificar el estado del proxy o balanceador de entrada y las probes de liveness/readiness.")

    if not summary_items:
        summary_items.append("No se detectaron patrones críticos evidentes en el volcado de logs.")
        recommendations.append("Inspeccionar trazas de depuración adicionales o activar modo interactivo.")

    return DeepOpsReport(
        is_success=True,
        summary=" ".join(summary_items),
        severity=severity,
        recommendations=tuple(recommendations),
        raw_details=content[:2000],
    )


def analyze_log(
    log_path: Path,
    mock: bool = False,
) -> DeepOpsReport:
    """Analiza un volcado de log generando un diagnóstico estructurado."""
    if not log_path.is_file():
        return DeepOpsReport(
            is_success=False,
            summary=f"No se encontró el archivo de log en {log_path}",
            severity="UNKNOWN",
            recommendations=(),
        )

    try:
        content = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return DeepOpsReport(
            is_success=False,
            summary=f"Error leyendo {log_path}: {exc}",
            severity="ERROR",
            recommendations=(),
        )

    report = _heuristic_log_analysis(content)
    if mock:
        return report
    # Presupuesto 0 $: el resumen lo hace el addon llm si está instalado.
    local = _local_summary(log_path)
    if not local:
        return report
    return DeepOpsReport(report.is_success, f"{report.summary} Resumen local: {local}", report.severity,
                         report.recommendations, report.raw_details)


def _local_summary(log_path: Path) -> str:
    """Resumen con ``llm_run(summarize, paths)`` del addon llm si está instalado y activo; "" si no."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import aecb_llm_locate as locate  # noqa: PLC0415

        addon = locate.find()
        if addon is None:
            return ""
        folder = log_path.resolve().parent
        result = locate.run_cli(addon, ["run", "summarize", "--path", str(log_path.resolve())], cwd=folder)
        return str(result.get("result", "")) if result and "error" not in result else ""
    except Exception:  # noqa: BLE001 - el resumen local es opcional
        return ""


def generate_postmortem_summary(issue_id: str, log_path: Path) -> str:
    """Genera una sección estructurada para integrar en un Post-Mortem 5W."""
    report = analyze_log(log_path)
    lines = [
        f"### Diagnóstico Asistido Deep Ops (Incidencia {issue_id})",
        "",
        f"- **Severidad Diagnosticada**: `{report.severity}`",
        f"- **Resumen Causal**: {report.summary}",
        "- **Recomendaciones SRE Inmediatas**:",
    ]
    for rec in report.recommendations:
        lines.append(f"  - {rec}")
    lines.append("")
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Análisis de logs con heurística y modelo local.")
    subparsers = parser.add_subparsers(dest="subcommand", help="Comandos disponibles")

    # status
    subparsers.add_parser("status", help="Dice si el modelo local está disponible.")

    # analyze-log
    p_log = subparsers.add_parser("analyze-log", help="Analiza un volcado de logs.")
    p_log.add_argument("--file", type=Path, required=True, help="Ruta al archivo de log.")
    p_log.add_argument("--mock", action="store_true", help="Fuerza análisis heurístico offline.")

    # postmortem
    p_pm = subparsers.add_parser("postmortem", help="Genera bloque para postmortem 5W.")
    p_pm.add_argument("--issue", type=str, required=True, help="ID de la incidencia.")
    p_pm.add_argument("--file", type=Path, required=True, help="Ruta al log de la incidencia.")

    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout, force=True)

    if args.subcommand == "status" or not args.subcommand:
        status = get_ops_status()
        logger.info("=== ESTADO DEEP OPS ===")
        logger.info("Modelo local: %s", "disponible" if status[KEY_LOCAL_LLM] else "no instalado (solo heurística)")
        return 0

    if args.subcommand == "analyze-log":
        report = analyze_log(args.file, args.mock)
        logger.info("\n=== REPORTE DE ANÁLISIS DE LOGS ===")
        logger.info("Estado:        %s", "ÉXITO" if report.is_success else "FALLIDO")
        logger.info("Severidad:     %s", report.severity)
        logger.info("Diagnóstico:   %s", report.summary)
        logger.info("Recomendaciones SRE:")
        for r in report.recommendations:
            logger.info("  • %s", r)
        return 0 if report.is_success else 1

    if args.subcommand == "postmortem":
        summary = generate_postmortem_summary(args.issue, args.file)
        logger.info("\n%s", summary)
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
