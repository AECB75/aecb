/**
 * Pruebas unitarias de los mods de aecb-mods (CA-08).
 * Compatibles con `claude plugin test` (Claude Code >= v2.1.287).
 */

import { register } from "./register";
import type { ModApi, ModOnRegistrar, ToolCallDecision, ToolCallEvent, UiRenderEvent, UiRenderResult } from "./types";

function createFakeApi(overrides?: Partial<ModApi>): ModApi {
  const store = new Map<string, unknown>();
  return {
    session: {
      usage: async () => ({ contextTokens: 20000, contextWindow: 200000 }),
    },
    state: {
      get: <T>(key: string) => store.get(key) as T | undefined,
      set: <T>(key: string, value: T) => {
        store.set(key, value);
      },
    },
    process: {
      run: async () => ({ exitCode: 0, stdout: "M README.md\n", stderr: "" }),
    },
    ui: {
      resolve: (e) => ({ rows: e.rows ?? [] }),
      ask: async () => "cancel",
      openPane: () => undefined,
      closePane: () => undefined,
    },
    ...overrides,
  };
}

function collectHandlers() {
  const handlers: Array<{ event: string; filter?: unknown; fn: (...args: unknown[]) => unknown }> = [];
  const registrar: ModOnRegistrar = ((...args: unknown[]) => {
    if (args.length === 2) {
      handlers.push({ event: String(args[0]), fn: args[1] as (...a: unknown[]) => unknown });
    } else {
      handlers.push({
        event: String(args[0]),
        filter: args[1],
        fn: args[2] as (...a: unknown[]) => unknown,
      });
    }
  }) as ModOnRegistrar;
  register(registrar);
  return handlers;
}

export async function runTests(): Promise<void> {
  const handlers = collectHandlers();
  const api = createFakeApi();

  // token-weather: AbovePrompt se actualiza tras turn.complete
  const onTurnComplete = handlers.find((h) => h.event === "turn.complete");
  const onAbovePrompt = handlers.find(
    (h) => h.event === "ui.render" && (h.filter as { component?: string } | undefined)?.component === "AbovePrompt",
  );
  if (!onTurnComplete || !onAbovePrompt) {
    throw new Error("Faltan handlers de token-weather.");
  }
  await onTurnComplete.fn({}, api);
  const rendered = (await onAbovePrompt.fn(
    { component: "AbovePrompt", rows: ["base"] } satisfies UiRenderEvent,
    api,
    async (e: UiRenderEvent): Promise<UiRenderResult> => ({ rows: e.rows }),
  )) as UiRenderResult;
  if (!rendered.rows?.some((r) => r.includes("[token-weather]"))) {
    throw new Error("token-weather no renderizó fila en AbovePrompt.");
  }

  // blast-radius: retiene rm -rf y devuelve deny fail-closed si falla process.run
  const onBash = handlers.find(
    (h) => h.event === "tool.call" && (h.filter as { tool?: string } | undefined)?.tool === "Bash",
  );
  if (!onBash) {
    throw new Error("Falta handler tool.call Bash.");
  }
  const failingApi = createFakeApi({
    process: {
      run: async () => {
        throw new Error("boom");
      },
    },
  });
  const decision = (await onBash.fn(
    { tool: "Bash", input: { command: "rm -rf ./tmp" } } satisfies ToolCallEvent,
    failingApi,
    async (): Promise<ToolCallDecision> => ({ allow: true }),
  )) as ToolCallDecision;
  if (!decision.deny || !decision.deny.includes("Fail-closed")) {
    throw new Error("blast-radius no aplicó deny fail-closed ante excepción.");
  }

  // replay-theater: /replay abre panel con ediciones del turno
  const onEdit = handlers.find(
    (h) => h.event === "tool.call" && Array.isArray((h.filter as { tool?: unknown } | undefined)?.tool),
  );
  const onReplay = handlers.find((h) => h.event === "command.run");
  const onPane = handlers.find(
    (h) => h.event === "ui.render" && (h.filter as { component?: string } | undefined)?.component === "Pane",
  );
  if (!onEdit || !onReplay || !onPane) {
    throw new Error("Faltan handlers de replay-theater.");
  }
  await onEdit.fn(
    { tool: "Edit", input: { file_path: "src/app.ts" } } satisfies ToolCallEvent,
    api,
    async (): Promise<ToolCallDecision> => ({ allow: true }),
  );
  await onReplay.fn({ command: "replay" }, api);
  const pane = (await onPane.fn(
    { component: "Pane", id: "replay-theater" } satisfies UiRenderEvent,
    api,
    async (): Promise<UiRenderResult> => ({}),
  )) as UiRenderResult;
  if (!pane.rows?.some((r) => r.includes("src/app.ts"))) {
    throw new Error("replay-theater no mostró la edición capturada.");
  }
}
