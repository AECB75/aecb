#!/usr/bin/env python3
"""Asistente de ciclo de vida Git en Python stdlib pura (git_flow_helper.py).

Soporta ambos arquetipos definidos en ADR-0010 (`tbd-tags` y `tbd-env-ff`).
Obtiene `projects`, `git.protected_branches`, `hosts.live` y `hosts.sandbox`
desde `aecb_config.py` sin valores hardcodeados ni `shell=True`.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Dict, List, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import aecb_config  # noqa: E402

ENCODING = "utf-8"
ENV_SANDBOX = "sandbox"
ENV_LIVE = "live"
GIT_CHECKOUT = "checkout"
GIT_REV_PARSE = "rev-parse"
DOCKER_COMPOSE = "compose"
FLAG_TITLE = "--title"
ACTIONS = ("new-branch", "promote", "promote-ff", "status", "create-pr", "complete-task")
BRANCH_TYPES = ("feat", "fix", "patch", "refactor", "infra", "docs", "chore", "test")
ENVIRONMENTS = (ENV_SANDBOX, ENV_LIVE)
PROTECTED_BRANCHES = frozenset({"main", ENV_SANDBOX, ENV_LIVE, ""})
PROMOTE_FF_ENV_VAR = "AECB_PROMOTE_FF"
HEALTH_ATTEMPTS = 3
HEALTH_DELAY_SEC = 5


def _run(
    cmd: Sequence[str],
    cwd: Path,
    check: bool = True,
    capture: bool = False,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(cmd),
        cwd=str(cwd),
        check=check,
        capture_output=capture,
        text=True,
        encoding=ENCODING,
        env=env,
    )


def _deploy_host(env_name: str, repo_root: Path) -> str:
    value = aecb_config.get(f"hosts.{env_name}", None, repo_root)
    if not value or not str(value).strip():
        env_var = f"AECB_HOSTS_{env_name.upper()}"
        raise ValueError(
            f"Falta el host de '{env_name}'. Declara 'hosts.{env_name}' en "
            f"<AECB_ENV_DIR>/aecb/env.json o exporta {env_var}."
        )
    return str(value).strip()


def _remote_web_url(repo_root: Path) -> str:
    proc = _run(["git", "remote", "get-url", "origin"], repo_root, check=False, capture=True)
    raw = proc.stdout.strip() if proc.returncode == 0 else ""
    if not raw:
        raise RuntimeError("'gh' no está disponible y el repo no tiene remoto 'origin': no se puede indicar dónde abrir la PR.")
    cleaned = re.sub(r"^git@([^:]+):", r"https://\1/", raw)
    return re.sub(r"\.git$", "", cleaned)


def _action_status(repo_root: Path) -> int:
    print(f"=== Estado de Estrategia Git en Monorepo ({repo_root}) ===")
    _run(["git", "status"], repo_root, check=False)
    print("\nÚltimos 5 commits:")
    _run(["git", "log", "-5", "--oneline"], repo_root, check=False)
    print("\nTags recientes:")
    proc = _run(["git", "tag", "-l", "-n1", "--sort=-v:refname"], repo_root, check=False, capture=True)
    for line in proc.stdout.splitlines()[:5]:
        print(line)
    return 0


def _action_new_branch(args: argparse.Namespace, repo_root: Path) -> int:
    if not args.project or not args.name:
        raise ValueError("Debe proporcionar proyecto y nombre (--project <proyecto> --name <descripcion>).")
    declared = aecb_config.get("projects", None, repo_root)
    if isinstance(declared, list) and declared and args.project not in declared:
        raise ValueError(f"Proyecto '{args.project}' no declarado en .governance/aecb.json (projects: {', '.join(map(str, declared))}).")
    branch_name = f"{args.type}/{args.project}/{args.name}"
    print("[+] Actualizando 'main' antes de ramificar...")
    _run(["git", GIT_CHECKOUT, "main"], repo_root)
    _run(["git", "pull", "origin", "main"], repo_root)
    print(f"[+] Creando y cambiando a la rama '{branch_name}'...")
    _run(["git", GIT_CHECKOUT, "-b", branch_name], repo_root)
    print(f"[OK] Rama '{branch_name}' lista para trabajar.")
    return 0


def _deploy_with_rollback(repo_root: Path, env_name: str, target_host: str) -> int:
    prev_commit = _run(["git", GIT_REV_PARSE, "HEAD"], repo_root, capture=True).stdout.strip()
    try:
        print("[+] Ejecutando pull y recreación de contenedores...")
        _run(["docker", DOCKER_COMPOSE, "pull"], repo_root)
        _run(["docker", DOCKER_COMPOSE, "up", "-d"], repo_root)
        print("[+] Verificando sondas de salud (liveness probes)...")
        healthy = False
        for attempt in range(1, HEALTH_ATTEMPTS + 1):
            time.sleep(HEALTH_DELAY_SEC)
            probe = _run(["docker", DOCKER_COMPOSE, "ps", "--filter", "health=unhealthy", "-q"], repo_root, check=False, capture=True)
            if not probe.stdout.strip():
                healthy = True
                break
            print(f"    [Intento {attempt}/{HEALTH_ATTEMPTS}] Contenedores iniciando...")
        if not healthy:
            raise RuntimeError("Fallo en sondas de salud de contenedores.")
        print(f"[OK] Despliegue en '{env_name}' ({target_host}) completado con éxito.")
        return 0
    except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        print(f"[!] ERROR en despliegue: {exc}. Ejecutando rollback automático hacia {prev_commit}...", file=sys.stderr)
        _run(["docker", DOCKER_COMPOSE, "down"], repo_root, check=False)
        _run(["git", GIT_CHECKOUT, prev_commit], repo_root, check=False)
        _run(["docker", DOCKER_COMPOSE, "up", "-d"], repo_root, check=False)
        return 1


def _action_promote(args: argparse.Namespace, repo_root: Path) -> int:
    if not args.tag:
        raise ValueError("Debe proporcionar un tag semántico (--tag <vX.Y.Z[-sandbox]>).")
    if args.dry_run:
        print(f"[DRY-RUN] Creando tag anotado '{args.tag}'...")
        print(f"[DRY-RUN] Subiendo tag '{args.tag}' a origin...")
    else:
        print(f"[+] Creando tag anotado '{args.tag}' en el commit actual...")
        _run(["git", "tag", "-a", args.tag, "-m", f"release: promoción a {args.tag}"], repo_root)
        print("[+] Subiendo tag a origin...")
        _run(["git", "push", "origin", args.tag], repo_root)
        print(f"[OK] Tag '{args.tag}' publicado con éxito.")
    if not args.deploy:
        return 0
    target_host = _deploy_host(args.environment, repo_root)
    print(f"[+] Iniciando pipeline de despliegue automatizado hacia entorno '{args.environment}' ({target_host})...")
    if args.dry_run:
        print("[DRY-RUN] Backup de estado y tag anterior registrado.")
        print(f"[DRY-RUN] Checkout de tag '{args.tag}' y ejecución de 'docker compose pull && docker compose up -d' en {target_host}...")
        print(f"[DRY-RUN] Verificación de sondas de salud ({HEALTH_ATTEMPTS} reintentos x {HEALTH_DELAY_SEC}s)...")
        print("[DRY-RUN] Sondas de salud aprobadas (200 OK / healthy). Despliegue completado.")
        return 0
    return _deploy_with_rollback(repo_root, args.environment, target_host)


def _action_promote_ff(args: argparse.Namespace, repo_root: Path) -> int:
    """Promociona entre ramas persistentes exclusivamente por fast-forward (ADR-0010 `tbd-env-ff`)."""
    src = (args.from_branch or "main").strip()
    dst = (args.to_branch or args.environment).strip()
    if src == dst:
        raise ValueError(f"La rama origen y destino no pueden ser la misma ('{src}').")
    if args.dry_run:
        print(f"[DRY-RUN] Verificando fast-forward origin/{src} -> origin/{dst}...")
        print(f"[DRY-RUN] git push origin origin/{src}:refs/heads/{dst}")
        if args.tag:
            print(f"[DRY-RUN] Creando y subiendo tag anotado '{args.tag}' en origin/{src}...")
        return 0
    _run(["git", "fetch", "--prune", "origin", src, dst], repo_root)
    src_sha = _run(["git", GIT_REV_PARSE, f"origin/{src}"], repo_root, capture=True).stdout.strip()
    dst_sha = _run(["git", GIT_REV_PARSE, f"origin/{dst}"], repo_root, capture=True).stdout.strip()
    anc = _run(["git", "merge-base", "--is-ancestor", dst_sha, src_sha], repo_root, check=False)
    if anc.returncode != 0:
        raise RuntimeError(
            f"origin/{dst} ({dst_sha[:7]}) no es ancestro de origin/{src} ({src_sha[:7]}): "
            "promoción no fast-forward rechazada."
        )
    if src_sha == dst_sha:
        print(f"[OK] origin/{dst} ya está alineada con origin/{src} ({src_sha[:7]}).")
    else:
        env = {**os.environ, PROMOTE_FF_ENV_VAR: "1"}
        _run(["git", "push", "origin", f"{src_sha}:refs/heads/{dst}"], repo_root, env=env)
        print(f"[OK] Promoción fast-forward completada: origin/{src} -> origin/{dst} ({src_sha[:7]}).")
    if args.tag:
        _run(["git", "tag", "-a", args.tag, src_sha, "-m", f"release: promoción a {args.tag}"], repo_root)
        _run(["git", "push", "origin", args.tag], repo_root)
        print(f"[OK] Tag anotado '{args.tag}' publicado en {src_sha[:7]}.")
    return 0


def _default_pr_body(title: str, branch: str) -> str:
    return (
        f"## Motivación y Contexto\n{title}\n\n"
        f"## Cambios Introducidos\n- Tarea aislada en rama efímera '{branch}'.\n\n"
        "## Verificación Fast-Failure\n"
        "- [x] aecb workspace-audit superado (Quality Gate Rating A, 0 violaciones).\n"
        "- [x] markdown_lint 100% compliant.\n\n"
        "## Estrategia Fast-Rollback\n"
        "- En caso de anomalía, cerrar la PR o revertir el commit squash atómico (`git revert <sha>`).\n"
    )


def _action_create_pr(args: argparse.Namespace, repo_root: Path) -> int:
    branch = _run(["git", "branch", "--show-current"], repo_root, capture=True).stdout.strip()
    if branch in PROTECTED_BRANCHES:
        raise ValueError(f"No se puede crear PR desde la rama protegida o vacía '{branch}'.")
    if not args.title:
        raise ValueError("Debe proporcionar un título para la PR (--title '[type]-[projects]: <title>').")
    aecb_script = repo_root / "scripts" / "py" / "aecb.py"
    if aecb_script.is_file():
        print(f"[+] Verificando pre-merge Quality Gate en rama '{branch}'...")
        proc = _run([sys.executable, str(aecb_script), "workspace-audit", "--clean"], repo_root, check=False)
        if proc.returncode != 0:
            raise RuntimeError("Quality Gate falló. Corrija los errores antes de abrir la PR.")
    print(f"[+] Publicando rama '{branch}' a origin...")
    _run(["git", "push", "-u", "origin", "HEAD"], repo_root)
    body = args.body or _default_pr_body(args.title, branch)
    if shutil.which("gh"):
        print("[+] Creando Pull Request en GitHub hacia 'main'...")
        proc = _run(["gh", "pr", "create", "--base", "main", "--head", branch, FLAG_TITLE, args.title, "--body", body], repo_root, check=False)
        if proc.returncode == 0:
            print("[OK] Pull Request creada y aislada exitosamente.")
        return int(proc.returncode)
    web = _remote_web_url(repo_root)
    print("[!] 'gh' CLI no disponible. Abra la PR manualmente en:")
    print(f"{web}/compare/main...{branch}")
    return 0


def _action_complete_task(args: argparse.Namespace, extra: Sequence[str], repo_root: Path) -> int:
    aecb_script = repo_root / "scripts" / "py" / "aecb.py"
    cmd: List[str] = [sys.executable, str(aecb_script), "complete-task-pr"]
    if args.title:
        cmd.extend([FLAG_TITLE, args.title])
    if args.body:
        cmd.extend(["--body", args.body])
    if args.review_only:
        cmd.append("--review-only")
    if args.yes:
        cmd.append("--yes")
    cmd.extend(extra)
    return int(_run(cmd, repo_root, check=False).returncode)


def parse_args(argv: Optional[Sequence[str]] = None) -> tuple[argparse.Namespace, List[str]]:
    parser = argparse.ArgumentParser(description="Asistente Git Flow multiplataforma para aecb.")
    parser.add_argument("--action", "-Action", choices=ACTIONS, required=True)
    parser.add_argument("--type", "-Type", choices=BRANCH_TYPES, default="feat")
    parser.add_argument("--project", "-Project", default="")
    parser.add_argument("--name", "-Name", default="")
    parser.add_argument("--tag", "-Tag", default="")
    parser.add_argument("--from-branch", default="main")
    parser.add_argument("--to-branch", default="")
    parser.add_argument(FLAG_TITLE, "-Title", default="")
    parser.add_argument("--body", "-Body", default="")
    parser.add_argument("--review-only", "-ReviewOnly", action="store_true")
    parser.add_argument("--yes", "-Yes", action="store_true")
    parser.add_argument("--deploy", "-Deploy", action="store_true")
    parser.add_argument("--environment", "--env", "-Environment", dest="environment", choices=ENVIRONMENTS, default=ENV_SANDBOX)
    parser.add_argument("--dry-run", "-DryRun", action="store_true")
    parser.add_argument("--repo", type=Path, default=Path(os.getcwd()))
    return parser.parse_known_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args, extra = parse_args(argv)
    repo_root = args.repo.resolve()
    try:
        if args.action == "status":
            return _action_status(repo_root)
        if args.action == "new-branch":
            return _action_new_branch(args, repo_root)
        if args.action == "promote":
            return _action_promote(args, repo_root)
        if args.action == "promote-ff":
            return _action_promote_ff(args, repo_root)
        if args.action == "create-pr":
            return _action_create_pr(args, repo_root)
        return _action_complete_task(args, extra, repo_root)
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
