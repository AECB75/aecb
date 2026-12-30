"""Tests del backlog compartido entre agentes (backlog.py)."""

import json
import subprocess
import sys
import threading
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import backlog  # noqa: E402
from backlog import (  # noqa: E402
    BacklogError,
    Context,
    brief_lines,
    iso,
    load_state,
    locate_repo,
    main,
    op_add,
    op_checkpoint,
    op_claim,
    op_done,
    op_epic_add,
    op_epic_close,
    op_epic_sync,
    op_handoff,
    op_init,
    op_list,
    op_next,
    op_transition,
    parse_backlog,
    save_state,
    slugify,
    utc_now,
    validate_id,
)

TODO_SAMPLE = """# Backlog

## 1. Backlog Activo

* [ ] **Tarea: Configurar TLS en el proxy**
  * **01 - ROLE:** SRE.

- [ ] **Migrar logs**
  <!-- aecb-task: id=logs epic=observabilidad -->

- [x] **Tarea vieja**

## Épica: Observabilidad

- [ ] **Exportar métricas**
"""


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "proyecto"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    (root / ".governance").mkdir()
    (root / ".governance" / "docs-map.json").write_text(json.dumps({"schema_version": 2}), encoding="utf-8")
    todo = root / "doc" / "06-backlog" / "TODO.md"
    todo.parent.mkdir(parents=True)
    todo.write_text(TODO_SAMPLE, encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-qm", "init")
    return root


def ctx_for(path: Path) -> Context:
    return Context(repo=locate_repo(path), cwd=path)


# ----------------------------------------------------------------- parser


def test_parse_backlog_ids_epics_and_done():
    parsed = parse_backlog(TODO_SAMPLE)
    ids = [t.task_id for t in parsed.tasks]
    assert ids == ["configurar-tls-en-el-proxy", "logs", "tarea-vieja", "exportar-metricas"]
    by_id = {t.task_id: t for t in parsed.tasks}
    assert by_id["logs"].epic == "observabilidad"
    assert by_id["exportar-metricas"].epic == "observabilidad"
    assert by_id["configurar-tls-en-el-proxy"].epic is None
    assert by_id["tarea-vieja"].done_mark is True
    assert [e.epic_id for e in parsed.epics] == ["observabilidad"]


def test_parse_duplicate_titles_get_suffix():
    parsed = parse_backlog("- [ ] **A**\n- [ ] **A**\n")
    assert [t.task_id for t in parsed.tasks] == ["a", "a-2"]


def test_slugify_and_validate_id():
    assert slugify("Tarea: Añadir Épica ÚNICA!") == "tarea-anadir-epica-unica"
    assert slugify("") == "tarea"
    assert validate_id("ok-1") == "ok-1"
    for bad in ("../x", "A", "a b", "a/b", "", "x" * 65):
        with pytest.raises(BacklogError):
            validate_id(bad)


# ----------------------------------------------------------------- estado compartido


def test_state_lives_in_git_common_dir(repo: Path):
    info = locate_repo(repo)
    assert info.is_git
    assert info.state_dir == (repo / ".git" / "aecb-backlog").resolve()


def test_claim_blocks_other_agent_and_next_skips(repo: Path):
    ctx = ctx_for(repo)
    entry = op_claim(ctx, "logs", "claude", None, False, False)
    assert entry["owner"] == "claude"
    assert entry["branch"] == "feat/proyecto/logs"
    with pytest.raises(BacklogError, match="la tiene claude"):
        op_claim(ctx, "logs", "agy", None, False, False)
    nxt = op_next(ctx, "agy", None)
    assert nxt is not None and nxt.task_id == "configurar-tls-en-el-proxy"
    rows = {r["id"]: r for r in op_list(ctx, None, None, False)}
    assert rows["logs"]["owner"] == "claude"
    assert "tarea-vieja" not in rows


def test_claim_same_agent_is_idempotent(repo: Path):
    ctx = ctx_for(repo)
    op_claim(ctx, "logs", "claude", None, False, False)
    assert op_claim(ctx, "logs", "claude", None, False, False)["owner"] == "claude"


def test_claim_done_task_fails(repo: Path):
    with pytest.raises(BacklogError, match="terminada"):
        op_claim(ctx_for(repo), "tarea-vieja", "claude", None, False, False)


def test_stale_claim_can_be_taken(repo: Path, monkeypatch: pytest.MonkeyPatch):
    ctx = ctx_for(repo)
    op_claim(ctx, "logs", "claude", None, False, False)
    state = load_state(ctx.repo)
    state["tasks"]["logs"]["updated"] = iso(utc_now() - timedelta(hours=5))
    save_state(ctx.repo, state)
    entry = op_claim(ctx, "logs", "agy", None, False, False)
    assert entry["owner"] == "agy"
    assert entry["previous_owner"] == "claude"
    monkeypatch.setenv("AECB_BACKLOG_TTL_HOURS", "10")
    state = load_state(ctx.repo)
    state["tasks"]["logs"]["updated"] = iso(utc_now() - timedelta(hours=5))
    save_state(ctx.repo, state)
    with pytest.raises(BacklogError):
        op_claim(ctx, "logs", "claude", None, False, False)


def test_concurrent_claims_have_single_winner(repo: Path):
    winners = []
    errors = []

    def attempt(agent: str) -> None:
        try:
            op_claim(ctx_for(repo), "configurar-tls-en-el-proxy", agent, None, False, False)
            winners.append(agent)
        except BacklogError as exc:
            errors.append(str(exc))

    threads = [threading.Thread(target=attempt, args=(a,)) for a in ("claude", "agy") * 4]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    owner = load_state(locate_repo(repo))["tasks"]["configurar-tls-en-el-proxy"]["owner"]
    assert set(winners) == {owner}
    assert errors


def test_worktree_shares_state(repo: Path):
    ctx = ctx_for(repo)
    entry = op_claim(ctx, "logs", "claude", None, True, False)
    wt = Path(entry["worktree"])
    assert wt.is_dir()
    assert wt == repo.parent / "proyecto.wt" / "logs"
    assert git(wt, "rev-parse", "--abbrev-ref", "HEAD").strip() == "feat/proyecto/logs"
    wt_ctx = ctx_for(wt)
    assert wt_ctx.repo.state_dir == ctx.repo.state_dir
    with pytest.raises(BacklogError):
        op_claim(wt_ctx, "logs", "agy", None, False, False)


# ----------------------------------------------------------------- checkpoint y relevo


def test_checkpoint_records_git_snapshot(repo: Path):
    ctx = ctx_for(repo)
    op_claim(ctx, "logs", "claude", None, False, False)
    (repo / "nuevo.txt").write_text("x", encoding="utf-8")
    assert op_checkpoint(ctx, "claude", None, "paso 1 hecho") == ["logs"]
    entry = load_state(ctx.repo)["tasks"]["logs"]
    assert entry["note"] == "paso 1 hecho"
    assert entry["current_branch"] == "main"
    assert entry["branch"] == "feat/proyecto/logs"
    assert "init" in entry["head"]
    assert "nuevo.txt" in entry["dirty"]


def test_checkpoint_adopts_real_task_branch(repo: Path):
    ctx = ctx_for(repo)
    op_claim(ctx, "logs", "claude", None, False, False)
    git(repo, "switch", "-q", "-c", "fix/proyecto/logs-rotacion")
    op_checkpoint(ctx, "claude", None, None)
    assert load_state(ctx.repo)["tasks"]["logs"]["branch"] == "fix/proyecto/logs-rotacion"


def test_checkpoint_without_tasks_is_noop(repo: Path):
    assert op_checkpoint(ctx_for(repo), "agy", None, None) == []


def test_handoff_writes_note_and_other_agent_continues(repo: Path):
    ctx = ctx_for(repo)
    op_claim(ctx, "logs", "claude", None, False, False)
    op_checkpoint(ctx, "claude", None, "falta el test de rotación")
    results = op_handoff(ctx, "claude", None, None, "agy")
    assert [tid for tid, _ in results] == ["logs"]
    note_file = results[0][1]
    content = note_file.read_text(encoding="utf-8")
    assert "falta el test de rotación" in content
    assert "backlog.py claim logs" in content
    assert op_next(ctx, "agy", None).task_id == "logs"
    entry = op_claim(ctx, "logs", "agy", None, False, False)
    assert entry["previous_owner"] == "claude"
    assert entry["branch"] == "feat/proyecto/logs"


def test_brief_lists_handoff_first(repo: Path):
    ctx = ctx_for(repo)
    op_claim(ctx, "configurar-tls-en-el-proxy", "agy", None, False, False)
    op_claim(ctx, "logs", "claude", None, False, False)
    op_handoff(ctx, "claude", "logs", "seguir", None)
    lines = brief_lines(ctx)
    assert len(lines) <= 15
    assert lines[1].startswith("- [handoff (claude)] logs")
    assert any("in_progress (agy)" in line for line in lines)


def test_brief_empty_without_backlog(tmp_path: Path):
    assert brief_lines(ctx_for(tmp_path)) == []


# ----------------------------------------------------------------- transiciones y cierre


def test_transition_protects_owner(repo: Path):
    ctx = ctx_for(repo)
    op_claim(ctx, "logs", "claude", None, False, False)
    with pytest.raises(BacklogError, match="es de claude"):
        op_transition(ctx, "logs", "agy", "blocked", "x", False)
    op_transition(ctx, "logs", "human", "todo", None, True)
    assert "owner" not in load_state(ctx.repo)["tasks"]["logs"]


def test_done_marks_and_archives(repo: Path):
    ctx = ctx_for(repo)
    op_claim(ctx, "logs", "claude", None, False, False)
    op_handoff(ctx, "claude", "logs", "x", None)
    op_claim(ctx, "logs", "agy", None, False, False)
    messages = op_done(ctx, "logs", "agy", "verificado", True, False)
    todo = ctx.repo.todo_path.read_text(encoding="utf-8")
    assert "Migrar logs" not in todo
    assert "Configurar TLS" in todo
    archived = list(ctx.repo.done_dir.glob("TODO_Migrar_logs_*.md"))
    assert archived
    assert not (ctx.repo.quick_dir / "HANDOFF_logs.md").exists()
    assert any("Archivada" in m for m in messages)


def test_done_without_archive_keeps_checked_task(repo: Path):
    ctx = ctx_for(repo)
    op_done(ctx, "logs", "claude", None, False, False)
    assert "- [x] **Migrar logs**" in ctx.repo.todo_path.read_text(encoding="utf-8")


def test_mark_done_relocates_task_by_id_not_stale_line(repo: Path):
    """H-07: otro agente edita TODO.md entre la lectura y el [x]; se marca la tarea correcta."""
    ctx = ctx_for(repo)
    stale = ctx.backlog().find("logs")
    path = ctx.repo.todo_path
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("## 1. Backlog Activo\n", "## 1. Backlog Activo\n\n- [ ] **Nueva arriba**\n"), encoding="utf-8")
    assert backlog.mark_done_in_todo(path, stale)
    after = path.read_text(encoding="utf-8")
    assert "- [ ] **Nueva arriba**" in after
    assert "- [x] **Migrar logs**" in after
    assert not backlog.mark_done_in_todo(path, stale)


def test_concurrent_done_processes_keep_every_mark(repo: Path):
    """CA-04: varios procesos cierran tareas a la vez sin perder marcas ni estado."""
    ctx = ctx_for(repo)
    ids = [op_add(ctx, f"Paralela {n}", None, f"par-{n}", None) for n in range(5)]
    git(repo, "commit", "-qam", "tareas")
    script = str(Path(backlog.__file__).resolve())
    procs = [
        subprocess.Popen(
            [sys.executable, script, "--repo", str(repo), "done", tid, "--agent", "claude"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        for tid in ids
    ]
    for proc in procs:
        _out, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err
    todo = ctx.repo.todo_path.read_text(encoding="utf-8")
    assert "- [ ] **Paralela" not in todo and "Configurar TLS" in todo
    assert len(list(ctx.repo.done_dir.glob("TODO_Paralela_*.md"))) == 5
    state = load_state(ctx.repo)["tasks"]
    assert all(state[tid]["status"] == "done" for tid in ids)


# ----------------------------------------------------------------- épicas y alta


def test_epic_add_task_sync_and_close(repo: Path):
    ctx = ctx_for(repo)
    epic_id = op_epic_add(ctx, "Backup nocturno", "Copias diarias verificadas")
    assert epic_id == "backup-nocturno"
    op_add(ctx, "Script de backup", epic_id, None, "**01 - ROLE:** SRE.")
    op_add(ctx, "Restaurar prueba", epic_id, "restaurar", None)
    parsed = parse_backlog(ctx.repo.todo_path.read_text(encoding="utf-8"))
    by_id = {t.task_id: t for t in parsed.tasks}
    assert by_id["script-de-backup"].epic == epic_id
    assert by_id["restaurar"].epic == epic_id
    summary = op_epic_sync(ctx, epic_id)
    assert summary[0]["total"] == 2 and summary[0]["counts"] == {"todo": 2}
    with pytest.raises(BacklogError, match="sin terminar"):
        op_epic_close(ctx, epic_id, "claude")
    assert op_next(ctx, "agy", epic_id).task_id == "script-de-backup"
    op_done(ctx, "script-de-backup", "agy", None, False, False)
    op_done(ctx, "restaurar", "agy", None, False, False)
    assert "cerrada" in op_epic_close(ctx, epic_id, "claude")[0]


def test_add_rejects_duplicates_and_unknown_epic(repo: Path):
    ctx = ctx_for(repo)
    with pytest.raises(BacklogError, match="Ya existe"):
        op_add(ctx, "Otra", None, "logs", None)
    with pytest.raises(BacklogError, match="No existe la épica"):
        op_add(ctx, "Otra", "inexistente", None, None)
    new_id = op_add(ctx, "Tarea suelta", None, None, None)
    text = ctx.repo.todo_path.read_text(encoding="utf-8")
    assert text.index("Tarea suelta") < text.index("Configurar TLS")
    assert new_id == "tarea-suelta"


# ----------------------------------------------------------------- init y CLI


def test_init_creates_structure_in_empty_repo(tmp_path: Path):
    root = tmp_path / "consumer-app"
    root.mkdir()
    git(root, "init", "-q")
    ctx = ctx_for(root)
    created = op_init(ctx)
    assert ".governance/docs-map.json" in created
    assert ctx.repo.todo_path.is_file()
    assert (root / "doc" / "06-backlog" / "quick").is_dir()
    assert op_list(ctx, None, None, False) == []
    assert op_init(ctx) == ["Nada que crear: el backlog ya existe."]


def test_init_respects_legacy_layout(tmp_path: Path):
    (tmp_path / "doc").mkdir()
    (tmp_path / "doc" / "TODO.md").write_text("- [ ] **X**\n", encoding="utf-8")
    ctx = ctx_for(tmp_path)
    op_init(ctx)
    assert not (tmp_path / ".governance").exists()
    assert [t.task_id for t in ctx.backlog().tasks] == ["x"]


def test_cli_auto_is_silent_and_never_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main(["--repo", str(tmp_path), "--quiet", "checkpoint", "--auto"]) == 0
    assert main(["--repo", str(tmp_path), "handoff", "--auto", "--agent", "claude"]) == 0
    assert capsys.readouterr().out == ""


def test_cli_flow_and_errors(repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch):
    base = ["--repo", str(repo)]
    assert main(base + ["claim", "logs", "--agent", "claude"]) == 0
    assert "Reclamada: logs" in capsys.readouterr().out
    assert main(base + ["claim", "logs", "--agent", "agy"]) == 1
    assert "la tiene claude" in capsys.readouterr().err
    monkeypatch.setenv("AECB_AGENT", "claude")
    assert main(base + ["handoff", "--note", "seguir con tests"]) == 0
    capsys.readouterr()
    assert main(base + ["list", "--brief"]) == 0
    out = capsys.readouterr().out
    assert "handoff (claude)" in out
    assert main(base + ["epic", "sync"]) == 0
    assert "Épica observabilidad" in capsys.readouterr().out
    monkeypatch.delenv("AECB_AGENT")
    assert main(base + ["next"]) == 1
    assert "--agent" in capsys.readouterr().err


def test_cli_json_output(repo: Path, capsys: pytest.CaptureFixture[str]):
    assert main(["--repo", str(repo), "--json", "list", "--all"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {r["id"] for r in rows} >= {"logs", "tarea-vieja"}


def test_lock_breaks_when_stale(repo: Path, monkeypatch: pytest.MonkeyPatch):
    ctx = ctx_for(repo)
    ctx.repo.state_dir.mkdir(parents=True, exist_ok=True)
    lock = ctx.repo.state_dir / backlog.LOCK_FILE_NAME
    lock.write_text("999 viejo", encoding="utf-8")
    import os
    import time
    import file_lock

    monkeypatch.setattr(file_lock, "pid_alive", lambda _pid: False)
    old = time.time() - 120
    os.utime(lock, (old, old))
    assert op_claim(ctx, "logs", "claude", None, False, False)["owner"] == "claude"
    assert not lock.exists()


# ----------------------------------------------------------------- GitHub Issues sync (GH #63)


def test_parse_backlog_extracts_issue_number():
    sample = (
        "# Backlog\n\n## 1. Backlog Activo\n\n"
        "- [ ] **Tarea con meta issue**\n"
        "  <!-- aecb-task: id=t1 issue=42 -->\n\n"
        "- [ ] **Tarea con id gh-63 (GH #63)**\n"
        "  <!-- aecb-task: id=gh-63 epic=flujo -->\n"
    )
    parsed = parse_backlog(sample)
    by_id = {t.task_id: t for t in parsed.tasks}
    assert by_id["t1"].issue == 42
    assert by_id["gh-63"].issue == 63


class FakeGitHubGateway:
    """Fake stdlib de GitHubGateway para pruebas sin monkeypatches ni subprocesos."""

    def __init__(self, issues=None, created_url: str = "https://github.com/AECB75/aecb/issues/88") -> None:
        self.calls = []
        self._issues = list(issues or [])
        self._created_url = created_url

    def run(self, cwd: Path, *args: str):
        self.calls.append(args)
        if args[:2] == ("issue", "create"):
            return self._created_url
        if args[:2] in (("issue", "close"), ("issue", "edit"), ("issue", "comment")):
            return ""
        return ""

    def fetch_issues(self, cwd: Path):
        self.calls.append(("issue", "list"))
        return list(self._issues)


def test_gh_sync_creates_closes_and_imports_issues(repo: Path):
    fake_gh = FakeGitHubGateway(
        issues=[
            {"number": 70, "title": "[feat]-[aecb]: issue remota abierta", "state": "OPEN", "url": "https://github.com/AECB75/aecb/issues/70"},
            {"number": 50, "title": "Tarea vieja", "state": "OPEN", "url": "https://github.com/AECB75/aecb/issues/50"},
        ],
        created_url="https://github.com/AECB75/aecb/issues/88",
    )
    ctx = Context(repo=locate_repo(repo), cwd=repo, gh=fake_gh)

    # Vincular tarea-vieja ([x]) con issue 50 para verificar close_done
    todo_text = ctx.repo.todo_path.read_text(encoding="utf-8").replace(
        "- [x] **Tarea vieja**",
        "- [x] **Tarea vieja**\n  <!-- aecb-task: id=tarea-vieja issue=50 -->",
    )
    ctx.repo.todo_path.write_text(todo_text, encoding="utf-8")

    result = backlog.op_gh_sync(
        ctx,
        create_missing=True,
        close_done=True,
        import_open=True,
    )
    assert 88 in result["created"]
    assert 50 in result["closed"]
    assert "gh-70" in result["imported"]

    updated_parsed = parse_backlog(ctx.repo.todo_path.read_text(encoding="utf-8"))
    by_id = {t.task_id: t for t in updated_parsed.tasks}
    assert "gh-70" in by_id
    assert by_id["gh-70"].issue == 70
    assert by_id["logs"].issue == 88


def test_cli_claim_and_done_with_gh_flag(repo: Path):
    fake_gh = FakeGitHubGateway()
    ctx = ctx_for(repo)
    backlog.op_add(ctx, "Tarea GH 63", None, "gh-63", None)

    assert main(["--repo", str(repo), "claim", "gh-63", "--agent", "agy", "--gh"], gh=fake_gh) == 0
    assert any(c[:2] == ("issue", "edit") and "63" in c for c in fake_gh.calls)

    assert main(["--repo", str(repo), "done", "gh-63", "--agent", "agy", "--no-archive", "--gh"], gh=fake_gh) == 0
    assert any(c[:2] == ("issue", "close") and "63" in c for c in fake_gh.calls)


def test_cli_session_context_returns_task_and_handoff(repo: Path, capsys):
    ctx = ctx_for(repo)
    backlog.op_add(ctx, "Preparar sesión automática", None, "auto-sess", None, issue=99)
    handoff_file = ctx.repo.quick_dir / "HANDOFF_auto-sess.md"
    handoff_file.parent.mkdir(parents=True, exist_ok=True)
    handoff_file.write_text("Falta conectar el launcher.", encoding="utf-8")

    capsys.readouterr()
    assert main(["--repo", str(repo), "--json", "session-context", "auto-sess"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["id"] == "auto-sess"
    assert payload["title"] == "Preparar sesión automática"
    assert payload["issue"] == 99
    assert payload["repo_root"] == str(ctx.repo.root)
    assert payload["handoff_note"] == "Falta conectar el launcher."


# ----------------------------------------------------------------- SQLite opt-in (GH #258)


def test_default_store_uses_json_and_does_not_create_db(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("AECB_BACKLOG_STORE", raising=False)
    ctx = ctx_for(repo)
    assert backlog.store_backend(ctx.repo) == "json"
    op_claim(ctx, "logs", "claude", None, False, False)
    assert (ctx.repo.state_dir / "state.json").is_file()
    assert not (ctx.repo.state_dir / "state.db").exists()


def test_sqlite_store_opt_in_via_env_and_does_not_touch_json(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AECB_BACKLOG_STORE", "sqlite")
    ctx = ctx_for(repo)
    assert backlog.store_backend(ctx.repo) == "sqlite"
    entry = op_claim(ctx, "logs", "agy", None, False, False)
    assert entry["owner"] == "agy"
    assert (ctx.repo.state_dir / "state.db").is_file()
    assert not (ctx.repo.state_dir / "state.json").exists()
    assert load_state(ctx.repo)["tasks"]["logs"]["owner"] == "agy"


def test_sqlite_store_opt_in_via_project_config_and_cli_flag(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.delenv("AECB_BACKLOG_STORE", raising=False)
    cfg_path = repo / ".governance" / "aecb.json"
    cfg_path.write_text(json.dumps({"backlog": {"store": "sqlite"}}), encoding="utf-8")
    ctx = ctx_for(repo)
    assert backlog.store_backend(ctx.repo) == "sqlite"
    assert main(["--repo", str(repo), "claim", "logs", "--agent", "claude"]) == 0
    assert (ctx.repo.state_dir / "state.db").is_file()
    capsys.readouterr()

    # CLI --store overrides config to json cleanly
    assert main(["--repo", str(repo), "--store", "json", "--json", "list", "--all"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {r["id"]: r["status"] for r in rows}["logs"] == "todo"

    # Invalid store backend fails explicitly
    monkeypatch.setenv("AECB_BACKLOG_STORE", "postgres")
    with pytest.raises(BacklogError, match="postgres"):
        backlog.store_backend(ctx.repo)


def test_sqlite_concurrent_claims_have_single_winner(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AECB_BACKLOG_STORE", "sqlite")
    winners = []
    errors = []

    def attempt(agent: str) -> None:
        try:
            op_claim(ctx_for(repo), "configurar-tls-en-el-proxy", agent, None, False, False)
            winners.append(agent)
        except BacklogError as exc:
            errors.append(str(exc))

    threads = [threading.Thread(target=attempt, args=(a,)) for a in ("claude", "agy") * 4]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    owner = load_state(locate_repo(repo))["tasks"]["configurar-tls-en-el-proxy"]["owner"]
    assert set(winners) == {owner}
    assert errors


# ----------------------------------------------------------------- Protocol ports & Context DI


def test_create_store_selects_json_and_sqlite_adapters(repo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("AECB_BACKLOG_STORE", raising=False)
    assert isinstance(backlog.create_store(locate_repo(repo)), backlog.JsonStateStore)
    assert isinstance(backlog.create_store(locate_repo(repo, store="sqlite")), backlog.SqliteStateStore)


def test_context_di_with_fake_store_handoffs_and_git_ports(repo: Path):
    from contextlib import contextmanager

    class MemoryStateStore:
        def __init__(self) -> None:
            self.data = {"version": 1, "tasks": {}}
            self.locks = 0

        def load(self):
            return json.loads(json.dumps(self.data))

        def save(self, state) -> None:
            self.data = json.loads(json.dumps(state))

        @contextmanager
        def lock(self):
            self.locks += 1
            yield

    class MemoryHandoffStore:
        def __init__(self, root: Path) -> None:
            self.root = root
            self.files = {}

        def read(self, task_id: str):
            return self.files.get(task_id)

        def write(self, task_id: str, content: str) -> Path:
            self.files[task_id] = content
            return self.root / f"HANDOFF_{task_id}.md"

        def delete(self, task_id: str) -> None:
            self.files.pop(task_id, None)

    class FakeGitRunner:
        def __init__(self) -> None:
            self.calls = []

        def run(self, cwd: Path, *args: str):
            self.calls.append(args)
            if args == ("rev-parse", "--abbrev-ref", "HEAD"):
                return "feat/proyecto/logs"
            if args[:2] == ("log", "-1"):
                return "abc1234 feat: fake commit"
            if args == ("status", "--porcelain"):
                return " M scripts/py/backlog.py"
            return ""

    mem_store = MemoryStateStore()
    mem_handoffs = MemoryHandoffStore(repo / "virtual-quick")
    fake_git = FakeGitRunner()
    ctx = Context(repo=locate_repo(repo), cwd=repo, store=mem_store, git=fake_git, handoffs=mem_handoffs)

    claimed = op_claim(ctx, "logs", "claude", None, False, False)
    assert claimed["owner"] == "claude"
    assert not (ctx.repo.state_dir / "state.json").exists()
    assert mem_store.locks == 1

    op_checkpoint(ctx, "claude", "logs", "en curso")
    assert any(c == ("status", "--porcelain") for c in fake_git.calls)

    results = op_handoff(ctx, "claude", "logs", "pasa a agy", "agy")
    assert results[0][0] == "logs"
    assert "logs" in mem_handoffs.files
    assert not (ctx.repo.quick_dir / "HANDOFF_logs.md").exists()

    sess = backlog.op_session_context(ctx, "logs")
    assert "pasa a agy" in (sess["handoff_note"] or "")

    op_done(ctx, "logs", "agy", "terminada", archive=False, force=True)
    assert "logs" not in mem_handoffs.files
    assert mem_store.data["tasks"]["logs"]["status"] == "done"


def test_backlog_domain_is_pure_without_io_imports():
    domain_src = (Path(__file__).resolve().parents[3] / "aecb-factory" / "scripts" / "py" / "backlog_domain.py").read_text(encoding="utf-8")
    assert "import subprocess" not in domain_src
    assert "import sqlite3" not in domain_src
    assert "import json" not in domain_src
# ----------------------------------------------------------------- GitHub Epics & Stitch


class CallableGateway(FakeGitHubGateway):
    """Gateway cuyo ``run`` y ``run_result`` delegan en funciones del test."""

    def __init__(self, run, run_result) -> None:
        super().__init__()
        self._run, self._run_result = run, run_result

    def run(self, cwd: Path, *args: str):
        return self._run(cwd, *args)

    def run_result(self, cwd: Path, *args: str):
        return self._run_result(cwd, *args)


def test_stitch_agent_supported_and_labeled():
    assert "stitch" in backlog.AGENTS
    assert backlog.agent_label("stitch") == "agent:stitch"
    assert backlog.agent_label("claude") == "agent:claude"
    assert backlog.agent_label("agy") == "agent:agy"
    assert backlog.agent_label("human") is None


def test_epic_gh_create_creates_parent_links_sub_issues_and_is_idempotent(repo: Path, capsys):
    created_titles = []
    api_calls = []
    next_issue = {"num": 100}

    def fake_run_gh(cwd: Path, *args: str):
        if args[:2] == ("issue", "create"):
            title_idx = args.index("--title") + 1
            created_titles.append((args[title_idx], list(args)))
            num = next_issue["num"]
            next_issue["num"] += 1
            return f"https://github.com/AECB75/aecb/issues/{num}"
        return ""

    def fake_run_gh_result(cwd: Path, *args: str):
        api_calls.append(args)
        if args[0] == "api" and "--jq" in args and ".id" in args:
            child_num = int(args[1].rsplit("/", 1)[-1])
            return 0, str(9000 + child_num), ""
        if args[0] == "api" and "POST" in args and args[3].endswith("/sub_issues"):
            return 0, "{}", ""
        return 0, "", ""

    gh = CallableGateway(fake_run_gh, fake_run_gh_result)

    assert main(["--repo", str(repo), "--json", "epic", "gh-create", "observabilidad", "--agent", "stitch"], gh=gh) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["epic_issue"] == 100
    assert first["created_epic"] is True
    assert set(first["created_children"]) == {101, 102}
    assert set(first["linked_sub_issues"]) == {101, 102}
    assert first["fallback_used"] is False

    parent_args = created_titles[0][1]
    assert "type:epic" in parent_args
    assert "agent:stitch" in parent_args

    todo_text = locate_repo(repo).todo_path.read_text(encoding="utf-8")
    assert "## Épica: Observabilidad (#100)" in todo_text
    assert [e.epic_id for e in parse_backlog(todo_text).epics] == ["observabilidad"]
    assert [e.issue for e in parse_backlog(todo_text).epics] == [100]

    post_calls = [c for c in api_calls if "POST" in c and any(a.endswith("/issues/100/sub_issues") for a in c)]
    assert len(post_calls) == 2
    assert any("sub_issue_id=9101" in c for c in post_calls)
    assert any("sub_issue_id=9102" in c for c in post_calls)

    created_titles.clear()
    assert main(["--repo", str(repo), "--json", "epic", "gh-create", "observabilidad", "--agent", "stitch"], gh=gh) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["epic_issue"] == 100
    assert second["created_epic"] is False
    assert second["created_children"] == []
    assert created_titles == []


def test_epic_gh_create_falls_back_to_task_list_on_403_404(repo: Path, caplog):
    edits = []
    next_issue = {"num": 200}

    def fake_run_gh(cwd: Path, *args: str):
        if args[:2] == ("issue", "create"):
            num = next_issue["num"]
            next_issue["num"] += 1
            return f"https://github.com/AECB75/aecb/issues/{num}"
        if args[:2] == ("issue", "view"):
            return "## 1. Motivación\n\nÉpica."
        if args[:2] == ("issue", "edit"):
            edits.append(args)
            return ""
        return ""

    def fake_run_gh_result(cwd: Path, *args: str):
        if "POST" in args and any(a.endswith("/sub_issues") for a in args):
            return 1, "", "gh: Resource not accessible by integration (HTTP 403)"
        return 0, "555", ""

    gh = CallableGateway(fake_run_gh, fake_run_gh_result)

    with caplog.at_level("WARNING", logger="backlog"):
        res = backlog.op_epic_gh_create(backlog.Context(repo=locate_repo(repo), cwd=repo, gh=gh), "observabilidad", agent="stitch")

    assert res["epic_issue"] == 200
    assert res["linked_sub_issues"] == []
    assert res["fallback_used"] is True
    assert set(res["fallback_children"]) == {201, 202}
    assert any("403/404" in rec.message for rec in caplog.records)
    assert edits
    body_arg = edits[-1][edits[-1].index("--body") + 1]
    assert "- [ ] #201" in body_arg and "- [ ] #202" in body_arg


def test_parity_diff_and_gh_sync_detect_missing_epic_issue_and_child_refs(repo: Path):
    todo_sample = (
        "# Backlog\n\n"
        "## Épica: Sin issue padre\n\n"
        "- [ ] **Tarea A**\n"
        "  <!-- aecb-task: id=tarea-a issue=11 -->\n\n"
        "## Épica: Con issue padre (#20)\n\n"
        "- [ ] **Tarea B sin ref**\n"
        "  <!-- aecb-task: id=tarea-b issue=21 -->\n\n"
        "- [ ] **Tarea C con ref**\n"
        "  <!-- aecb-task: id=tarea-c issue=22 -->\n"
    )
    parsed = parse_backlog(todo_sample)
    gh_issues = [
        {"number": 11, "state": "OPEN", "body": "sin padre"},
        {"number": 20, "state": "OPEN", "body": "## 1. Motivación\nÉpica 20"},
        {"number": 21, "state": "OPEN", "body": "no menciona la épica"},
        {"number": 22, "state": "OPEN", "body": "Refs #20"},
    ]
    diff = backlog.parity_diff(parsed, gh_issues)
    assert diff["epic_without_open_issue"] == ["sin-issue-padre"]
    assert diff["task_missing_epic_ref"] == ["tarea-b (#21 -> epic #20)"]

    ctx = ctx_for(repo)
    ctx.repo.todo_path.write_text(todo_sample, encoding="utf-8")
    ctx = backlog.Context(repo=ctx.repo, cwd=ctx.cwd, gh=FakeGitHubGateway(issues=gh_issues))
    sync_res = backlog.op_gh_sync(ctx, sync_bodies=False)
    assert sync_res["epic_without_open_issue"] == ["sin-issue-padre"]
    assert sync_res["task_missing_epic_ref"] == ["tarea-b (#21 -> epic #20)"]
