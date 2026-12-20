"""Doble hermético en memoria de google.antigravity (v0.1.24) para tests sin red ni binario."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


class BuiltinTools(Enum):
    RUN_COMMAND = "run_command"
    VIEW_FILE = "view_file"
    WRITE_FILE = "write_file"
    LIST_DIR = "list_dir"

    @classmethod
    def default(cls) -> List["BuiltinTools"]:
        return [cls.RUN_COMMAND, cls.VIEW_FILE, cls.WRITE_FILE, cls.LIST_DIR]


class StopDecision(Enum):
    STOP = "stop"
    CONTINUE = "continue"


class ToolExecutionError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        tool_name: str = "run_command",
        command: str = "",
        exit_code: int = 1,
    ) -> None:
        super().__init__(message)
        self.tool_name = tool_name
        self.command = command
        self.exit_code = exit_code


@dataclass(frozen=True)
class PolicyRule:
    kind: str
    target: Optional[str] = None
    workspaces: Tuple[str, ...] = field(default_factory=tuple)
    when: Optional[Callable[[Dict[str, Any]], bool]] = None
    reason: str = ""


class FakePolicyNamespace:
    @staticmethod
    def workspace_only(workspaces: Sequence[str]) -> PolicyRule:
        return PolicyRule(kind="workspace_only", workspaces=tuple(str(w) for w in workspaces))

    @staticmethod
    def deny(
        target: str,
        *,
        when: Optional[Callable[[Dict[str, Any]], bool]] = None,
        reason: str = "",
    ) -> PolicyRule:
        return PolicyRule(kind="deny", target=target, when=when, reason=reason)

    @staticmethod
    def allow_all() -> PolicyRule:
        return PolicyRule(kind="allow_all")


@dataclass(frozen=True)
class RunCommandConfig:
    enable_sandbox: bool = False
    enable_daemons: bool = True
    timeout_seconds: float = 60.0


@dataclass(frozen=True)
class CapabilitiesConfig:
    run_command_config: Optional[RunCommandConfig] = None


@dataclass
class SubagentCapabilities:
    enabled_tools: Optional[List[BuiltinTools]] = None

    def __post_init__(self) -> None:
        if self.enabled_tools is None:
            # Simula el comportamiento real del SDK: vacío habilita todas las herramientas.
            self.enabled_tools = BuiltinTools.default()


@dataclass(frozen=True)
class SubagentConfig:
    name: str
    description: str = ""
    system_instructions: str = ""
    capabilities: Optional[SubagentCapabilities] = None


@dataclass(frozen=True)
class CompactionConfig:
    token_threshold: int = 120_000


@dataclass(frozen=True)
class QuestionResponse:
    skipped: bool = False
    answer: str = ""


@dataclass(frozen=True)
class HookResult:
    allow: bool = True
    reason: str = ""
    modified_args: Optional[Dict[str, Any]] = None
    overwrite_result: Optional[str] = None
    decision: Optional[StopDecision] = None
    message: str = ""


@dataclass(frozen=True)
class FakeUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class DeprecatedStep:
    @property
    def usage_metadata(self) -> Any:
        raise AssertionError("Step.usage_metadata está deprecado en SDK v0.1.24 y no debe leerse")


@dataclass
class FakeConversation:
    last_turn_usage: Optional[FakeUsage] = None
    total_usage: Optional[FakeUsage] = None
    trajectory_usages: Optional[List[FakeUsage]] = None
    steps: List[DeprecatedStep] = field(default_factory=list)


@dataclass
class FakeResponse:
    text: str = ""
    usage_metadata: Optional[FakeUsage] = None


class _BaseAgentConfig:
    def __init__(self, **kwargs: Any) -> None:
        self.fields: Dict[str, Any] = dict(kwargs)
        for key, value in kwargs.items():
            setattr(self, key, value)


class LocalOpenAIAgentConfig(_BaseAgentConfig):
    pass


class LiteRTAgentConfig(_BaseAgentConfig):
    pass


class LocalAgentConfig(_BaseAgentConfig):
    pass


class FakeAgent:
    def __init__(self, config: Any = None, sandbox_status: Any = None) -> None:
        self.config = config
        self.sandbox_status = sandbox_status


class FakeHooksNamespace:
    def __init__(self) -> None:
        self.registered: Dict[str, Callable[..., Any]] = {}

    def _register(self, name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            self.registered[name] = fn
            return fn

        return decorator

    def on_session_start(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("on_session_start")

    def on_session_end(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("on_session_end")

    def pre_turn(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("pre_turn")

    def post_turn(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("post_turn")

    def pre_tool_call_decide(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("pre_tool_call_decide")

    def post_tool_call(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("post_tool_call")

    def on_tool_error(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("on_tool_error")

    def on_interaction(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("on_interaction")

    def on_compaction(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("on_compaction")

    def stop(self, fn: Optional[Callable[..., Any]] = None) -> Any:
        return fn if fn is not None else self._register("stop")


def build_fake_sdk(version: str = "0.1.24") -> SimpleNamespace:
    return SimpleNamespace(
        __version__=version,
        BuiltinTools=BuiltinTools,
        StopDecision=StopDecision,
        ToolExecutionError=ToolExecutionError,
        policy=FakePolicyNamespace(),
        RunCommandConfig=RunCommandConfig,
        CapabilitiesConfig=CapabilitiesConfig,
        SubagentCapabilities=SubagentCapabilities,
        SubagentConfig=SubagentConfig,
        CompactionConfig=CompactionConfig,
        QuestionResponse=QuestionResponse,
        HookResult=HookResult,
        LocalOpenAIAgentConfig=LocalOpenAIAgentConfig,
        LiteRTAgentConfig=LiteRTAgentConfig,
        LocalAgentConfig=LocalAgentConfig,
        Agent=FakeAgent,
        hooks=FakeHooksNamespace(),
    )
