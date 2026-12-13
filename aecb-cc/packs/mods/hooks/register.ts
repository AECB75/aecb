import type {
  ModApi,
  ModOnRegistrar,
  ToolCallDecision,
  ToolCallEvent,
  UiRenderEvent,
  UiRenderResult,
} from "./types";

const MAX_WEATHER_TURNS = 12;
const MAX_REPLAY_EDITS = 25;
const BLAST_TIMEOUT_MS = 2000;
const BLAST_MAX_ENTRIES = 50;

const STATE_WEATHER = "aecb.tokenWeather";
const STATE_BLAST = "aecb.blastRadius";
const STATE_REPLAY = "aecb.replayTheater";

const DESTRUCTIVE_PATTERNS: ReadonlyArray<{ label: string; pattern: RegExp }> = [
  { label: "rm -rf", pattern: /\brm\s+-[a-zA-Z]*r[a-zA-Z]*f|\brm\s+-[a-zA-Z]*f[a-zA-Z]*r/ },
  { label: "git reset --hard", pattern: /\bgit\s+reset\s+--hard\b/ },
  { label: "git push --force", pattern: /\bgit\s+push\s+(?:--force|-f|--force-with-lease)\b/ },
  { label: "git clean -fd", pattern: /\bgit\s+clean\s+-[a-zA-Z]*f[a-zA-Z]*d|\bgit\s+clean\s+-[a-zA-Z]*d[a-zA-Z]*f/ },
  { label: "DROP TABLE/DATABASE", pattern: /\bDROP\s+(?:TABLE|DATABASE)\b/i },
];

interface WeatherState {
  series: number[];
  lastDelta: number;
  windowSize: number;
}

interface BlastState {
  active: boolean;
  label: string;
  command: string;
  entries: string[];
}

interface ReplayEdit {
  tool: string;
  path: string;
  summary: string;
}

interface ReplayState {
  open: boolean;
  cursor: number;
  edits: ReplayEdit[];
}

function matchDestructive(command: string): string | null {
  for (const item of DESTRUCTIVE_PATTERNS) {
    if (item.pattern.test(command)) {
      return item.label;
    }
  }
  return null;
}

function formatWeatherRow(state: WeatherState): string {
  const latest = state.series[state.series.length - 1] ?? 0;
  const pct = state.windowSize > 0 ? Math.round((latest / state.windowSize) * 100) : 0;
  const sign = state.lastDelta >= 0 ? "+" : "";
  return `[token-weather] ${latest} toks (${pct}%) | delta ${sign}${state.lastDelta} | turnos ${state.series.length}/${MAX_WEATHER_TURNS}`;
}

async function inspectBlastRadius(command: string, $: ModApi): Promise<string[]> {
  const probe = await $.process.run(
    ["git", "status", "--short"],
    { timeoutMs: BLAST_TIMEOUT_MS, readOnly: true },
  );
  if (probe.exitCode !== 0) {
    return [`dry-run no disponible para: ${command.slice(0, 80)}`];
  }
  const lines = probe.stdout
    .split(/\r?\n/)
    .map((ln) => ln.trim())
    .filter(Boolean);
  return lines.slice(0, BLAST_MAX_ENTRIES);
}

export function register(on: ModOnRegistrar): void {
  // 1) token-weather: pronóstico compacto en AbovePrompt (<= 12 turnos)
  on("session.start", (_e, $) => {
    $.state.set<WeatherState>(STATE_WEATHER, { series: [], lastDelta: 0, windowSize: 200000 });
    $.state.set<ReplayState>(STATE_REPLAY, { open: false, cursor: 0, edits: [] });
  });

  on("turn.complete", async (_e, $) => {
    const usage = await $.session.usage();
    const total = usage.contextTokens ?? (usage.inputTokens ?? 0) + (usage.outputTokens ?? 0);
    const windowSize = usage.contextWindow ?? 200000;
    const prev = $.state.get<WeatherState>(STATE_WEATHER) ?? { series: [], lastDelta: 0, windowSize };
    const lastValue = prev.series[prev.series.length - 1] ?? 0;
    const nextSeries = [...prev.series, total].slice(-MAX_WEATHER_TURNS);
    $.state.set<WeatherState>(STATE_WEATHER, {
      series: nextSeries,
      lastDelta: total - lastValue,
      windowSize,
    });
  });

  on("ui.render", { component: "AbovePrompt" }, async (e: UiRenderEvent, $, next): Promise<UiRenderResult> => {
    const base = await next(e);
    const weather = $.state.get<WeatherState>(STATE_WEATHER);
    const resolved = $.ui.resolve(e);
    const rows = [...(resolved?.rows ?? base.rows ?? [])];
    if (weather && weather.series.length > 0) {
      rows.push(formatWeatherRow(weather));
    }
    return { ...base, rows };
  });

  // 2) blast-radius: intercepción fail-closed de Bash destructivo
  on("tool.call", { tool: "Bash" }, async (e: ToolCallEvent, $, next): Promise<ToolCallDecision> => {
    return Promise.resolve()
      .then(async (): Promise<ToolCallDecision> => {
        const command = typeof e.input?.command === "string" ? e.input.command : "";
        const label = matchDestructive(command);
        if (!label) {
          return next(e);
        }
        const entries = await inspectBlastRadius(command, $);
        $.state.set<BlastState>(STATE_BLAST, { active: true, label, command, entries });
        $.ui.openPane?.("blast-radius");
        const choice = await $.ui.ask(
          `[blast-radius] Comando destructivo (${label}). ${entries.length} entrada(s) en workspace.`,
          [
            { label: "Proceed", value: "proceed" },
            { label: "Cancel", value: "cancel" },
          ],
        );
        $.state.set<BlastState>(STATE_BLAST, { active: false, label, command, entries });
        $.ui.closePane?.("blast-radius");
        if (choice === "proceed") {
          return next(e);
        }
        return { deny: `[blast-radius] Cancelado por el usuario (${label}).` };
      })
      .catch((err: unknown): ToolCallDecision => {
        const msg = err instanceof Error ? err.message : String(err);
        return { deny: `[blast-radius] Fail-closed ante error interno: ${msg}` };
      });
  });

  // 3) replay-theater: visor navegable de ediciones del último turno (/replay)
  on("turn.start", (_e, $) => {
    const cur = $.state.get<ReplayState>(STATE_REPLAY);
    $.state.set<ReplayState>(STATE_REPLAY, { open: false, cursor: 0, edits: cur?.edits ? [] : [] });
  });

  on("tool.call", { tool: ["Edit", "Write"] }, async (e: ToolCallEvent, $, next): Promise<ToolCallDecision> => {
    return Promise.resolve()
      .then(async (): Promise<ToolCallDecision> => {
        const path = typeof e.input?.file_path === "string" ? e.input.file_path : String(e.input?.path ?? "unknown");
        const result = await next(e);
        const cur = $.state.get<ReplayState>(STATE_REPLAY) ?? { open: false, cursor: 0, edits: [] };
        const nextEdits = [
          ...cur.edits,
          { tool: e.tool, path, summary: String(e.result?.diff ?? `${e.tool} ${path}`).slice(0, 240) },
        ].slice(-MAX_REPLAY_EDITS);
        $.state.set<ReplayState>(STATE_REPLAY, { ...cur, edits: nextEdits });
        return result;
      })
      .catch((err: unknown): ToolCallDecision => {
        const msg = err instanceof Error ? err.message : String(err);
        return { deny: `[replay-theater] Fail-closed ante error interno: ${msg}` };
      });
  });

  on("command.run", { command: "replay" }, (_e, $) => {
    const cur = $.state.get<ReplayState>(STATE_REPLAY) ?? { open: false, cursor: 0, edits: [] };
    $.state.set<ReplayState>(STATE_REPLAY, { ...cur, open: true, cursor: 0 });
    $.ui.openPane?.("replay-theater");
  });

  on("ui.render", { component: "Pane" }, async (e: UiRenderEvent, $, next): Promise<UiRenderResult> => {
    const base = await next(e);
    if (e.id === "blast-radius") {
      const blast = $.state.get<BlastState>(STATE_BLAST);
      if (blast?.active) {
        return {
          ...base,
          title: `Blast Radius: ${blast.label}`,
          rows: blast.entries.length > 0 ? blast.entries : [blast.command],
        };
      }
    }
    if (e.id === "replay-theater") {
      const replay = $.state.get<ReplayState>(STATE_REPLAY);
      if (replay?.open) {
        const current = replay.edits[replay.cursor];
        const total = replay.edits.length;
        const rows = current
          ? [`[${replay.cursor + 1}/${total}] ${current.tool} ${current.path}`, current.summary]
          : ["Sin ediciones capturadas en el último turno."];
        return {
          ...base,
          title: "Replay Theater",
          rows,
          actions: [
            {
              label: "Prev",
              onPress: () => {
                const nextCursor = Math.max(0, replay.cursor - 1);
                $.state.set<ReplayState>(STATE_REPLAY, { ...replay, cursor: nextCursor });
              },
            },
            {
              label: "Next",
              onPress: () => {
                const maxIdx = Math.max(0, total - 1);
                const nextCursor = Math.min(maxIdx, replay.cursor + 1);
                $.state.set<ReplayState>(STATE_REPLAY, { ...replay, cursor: nextCursor });
              },
            },
            {
              label: "Close",
              onPress: () => {
                $.state.set<ReplayState>(STATE_REPLAY, { ...replay, open: false });
                $.ui.closePane?.("replay-theater");
              },
            },
          ],
        };
      }
    }
    return base;
  });
}

export default register;
