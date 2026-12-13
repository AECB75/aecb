/**
 * Tipos locales mínimos compatibles con la API oficial de Claude Code Mods (v2.1.287+).
 * Permite type-checking con `tsc --noEmit` sin depender de paquetes externos de pago.
 */

export interface ModSessionUsage {
  inputTokens?: number;
  outputTokens?: number;
  contextTokens?: number;
  contextWindow?: number;
}

export interface ModProcessResult {
  exitCode: number;
  stdout: string;
  stderr: string;
}

export interface ModAskChoice {
  label: string;
  value: string;
}

export interface ModApi {
  session: {
    usage(): Promise<ModSessionUsage> | ModSessionUsage;
  };
  state: {
    get<T>(key: string): T | undefined;
    set<T>(key: string, value: T): void;
  };
  process: {
    run(
      cmd: string[],
      options?: { timeoutMs?: number; readOnly?: boolean },
    ): Promise<ModProcessResult>;
  };
  ui: {
    resolve(event: UiRenderEvent): UiRenderResult | undefined;
    ask(prompt: string, choices: ModAskChoice[]): Promise<string>;
    openPane?(id: string): void;
    closePane?(id: string): void;
  };
}

export interface ToolCallEvent {
  tool: string;
  input?: Record<string, unknown>;
  result?: { diff?: string; path?: string };
}

export interface ToolCallDecision {
  allow?: boolean;
  deny?: string;
}

export interface UiRenderEvent {
  component: "AbovePrompt" | "Pane";
  id?: string;
  rows?: string[];
  title?: string;
  actions?: Array<{ label: string; onPress: () => void }>;
}

export interface UiRenderResult {
  rows?: string[];
  title?: string;
  actions?: Array<{ label: string; onPress: () => void }>;
}

export interface CommandRunEvent {
  command: string;
  args?: string[];
}

export type ModNextFn<TEvent, TResult> = (event: TEvent) => Promise<TResult> | TResult;

export interface ModOnRegistrar {
  (event: "session.start", handler: (e: Record<string, unknown>, $: ModApi) => Promise<void> | void): void;
  (event: "turn.start", handler: (e: Record<string, unknown>, $: ModApi) => Promise<void> | void): void;
  (event: "turn.complete", handler: (e: Record<string, unknown>, $: ModApi) => Promise<void> | void): void;
  (
    event: "tool.call",
    filter: { tool: string | string[] },
    handler: (
      e: ToolCallEvent,
      $: ModApi,
      next: ModNextFn<ToolCallEvent, ToolCallDecision>,
    ) => Promise<ToolCallDecision>,
  ): void;
  (
    event: "command.run",
    filter: { command: string },
    handler: (e: CommandRunEvent, $: ModApi) => Promise<void> | void,
  ): void;
  (
    event: "ui.render",
    filter: { component: "AbovePrompt" | "Pane" },
    handler: (
      e: UiRenderEvent,
      $: ModApi,
      next: ModNextFn<UiRenderEvent, UiRenderResult>,
    ) => Promise<UiRenderResult>,
  ): void;
}
