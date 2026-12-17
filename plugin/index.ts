// language: TypeScript, file: index.ts, runtime: OpenCode 2 plugin host (bun), target: dictate.exe control api
//
// OpenCode plugin for the dictate app. The app is a standalone Windows exe that
// drives Chrome's Web Speech API (no API key) and exposes a localhost control
// API on 127.0.0.1:8767:
//
//   GET /state   -> { listening, ready, language, chars }
//   GET /toggle  -> start <-> stop listening
//   GET /start   -> start listening
//   GET /stop    -> stop listening
//   GET /show    -> bring the window up
//   GET /quit    -> graceful quit
//
// Every action except /state needs the "X-Dictate: 1" header, so a web page
// can't toggle the mic with an <img> or a link.
//
// Structural typing only — no runtime imports from @opencode/plugin, so a
// missing/moved types package can never fail plugin load.
import { spawn } from "node:child_process"
import { existsSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const CTRL = "http://127.0.0.1:8767"

type DictateState = {
  listening: boolean
  ready: boolean
  language: string
  chars: number
}

type CmdEditor = { add: (def: { name: string; description?: string; execute: (input: any) => Promise<void> }) => void }
type ToolEditor = { add: (def: Record<string, unknown>) => void }
type Ctx = {
  options?: Record<string, unknown>
  command?: { transform: (cb: (editor: CmdEditor) => void) => Promise<unknown> | unknown }
  tool?: { transform: (cb: (editor: ToolEditor) => void) => Promise<unknown> | unknown }
}

// ---------------------------------------------------------------- root lookup
function here(): string {
  try {
    return dirname(fileURLToPath(import.meta.url))
  } catch {
    return process.cwd()
  }
}

function readRootTxt(): string | undefined {
  try {
    const p = join(here(), "root.txt")
    if (!existsSync(p)) return undefined
    const line = readFileSync(p, "utf8").trim().split(/\r?\n/)[0]?.trim()
    return line || undefined
  } catch {
    return undefined
  }
}

function projectRoot(ctx?: Ctx): string | undefined {
  const fromOpt = typeof ctx?.options?.root === "string" ? (ctx.options.root as string) : undefined
  const candidates = [
    process.env.DICTATE_ROOT,
    fromOpt,
    readRootTxt(),
    // plugin copied inside the project: <root>/plugin/index.ts
    (() => {
      try {
        return dirname(here())
      } catch {
        return undefined
      }
    })(),
  ]
  for (const c of candidates) {
    if (!c) continue
    if (existsSync(join(c, "dist", "dictate.exe")) || existsSync(join(c, "app", "__main__.py"))) return c
  }
  return candidates.find((c): c is string => !!c)
}

// ------------------------------------------------------------------ control
async function ctrl(path: string, timeoutMs = 1200): Promise<any | undefined> {
  try {
    const headers: Record<string, string> = path === "/state" ? {} : { "X-Dictate": "1" }
    const res = await fetch(`${CTRL}${path}`, { headers, signal: AbortSignal.timeout(timeoutMs) })
    if (!res.ok) return undefined
    const text = await res.text()
    try {
      return JSON.parse(text)
    } catch {
      return { raw: text }
    }
  } catch {
    return undefined
  }
}

async function getState(timeoutMs = 900): Promise<DictateState | undefined> {
  const s = await ctrl("/state", timeoutMs)
  if (!s || typeof s !== "object") return undefined
  return s as DictateState
}

function spawnApp(ctx?: Ctx): { ok: boolean; how?: string; error?: string } {
  const root = projectRoot(ctx)
  if (!root) return { ok: false, error: "dictate root not found (set DICTATE_ROOT or root.txt)" }
  const exe = process.env.DICTATE_EXE || (typeof ctx?.options?.exe === "string" ? (ctx.options.exe as string) : "")
  const exePath = exe && existsSync(exe) ? exe : join(root, "dist", "dictate.exe")
  try {
    if (existsSync(exePath)) {
      const child = spawn(exePath, ["--minimized"], {
        detached: true,
        stdio: "ignore",
        windowsHide: false,
      })
      child.unref()
      return { ok: true, how: exePath }
    }
    const pyw = join(root, ".venv", "Scripts", "pythonw.exe")
    const py = existsSync(pyw) ? pyw : join(root, ".venv", "Scripts", "python.exe")
    if (existsSync(py)) {
      const child = spawn(py, ["-m", "app", "--minimized"], {
        cwd: root,
        detached: true,
        stdio: "ignore",
        windowsHide: true,
      })
      child.unref()
      return { ok: true, how: py }
    }
    return { ok: false, error: `dictate.exe not found at ${exePath}` }
  } catch (e) {
    return { ok: false, error: String(e) }
  }
}

async function waitReady(ms: number): Promise<DictateState | undefined> {
  const end = Date.now() + ms
  while (Date.now() < end) {
    const s = await getState(700)
    if (s && s.ready) return s
    await new Promise((r) => setTimeout(r, 300))
  }
  return getState(700)
}

let booting: Promise<DictateState | undefined> | undefined

async function ensureApp(ctx?: Ctx, waitMs = 12000): Promise<{ state?: DictateState; error?: string }> {
  const existing = await getState(900)
  if (existing) {
    // app process is up; if the speech page is still warming, give it a beat
    if (existing.ready) return { state: existing }
    const warmed = await waitReady(waitMs)
    return warmed ? { state: warmed } : { state: existing }
  }
  if (!booting) {
    booting = (async () => {
      const launched = spawnApp(ctx)
      if (!launched.ok) return undefined
      const s = await waitReady(waitMs)
      booting = undefined
      return s
    })()
  }
  const s = await booting
  if (!s) return { error: "dictate app did not come up — check %LOCALAPPDATA%\\dictate\\dictate.log" }
  return { state: s }
}

function summarize(s: DictateState | undefined): string {
  if (!s) return "dictate: app not reachable"
  const mood = s.listening ? "listening" : s.ready ? "ready" : "starting"
  return `dictate: ${mood} · lang ${s.language_label || s.language} · ${s.chars} chars so far`
}

// ------------------------------------------------------------------- plugin
const dictatePlugin = {
  id: "dictate",
  async setup(ctx: Ctx) {
    // Start the exe alongside OpenCode so the pill is ready before the first ask.
    void ensureApp(ctx).catch(() => {})

    if (ctx.command?.transform) {
      await ctx.command.transform((editor) => {
        editor.add({
          name: "dictate",
          description: "Start or stop dictate voice typing (no API key, Chrome Web Speech). Text is typed live into the focused field.",
          execute: async () => {
            const { state, error } = await ensureApp(ctx)
            if (error) return
            // ready but toggling: give the speech page a moment to attach after cold boot
            await ctrl("/toggle", 1500)
            void state
          },
        })
        editor.add({
          name: "dictate-window",
          description: "Bring up the dictate window (transcript, language picker, settings).",
          execute: async () => {
            await ensureApp(ctx)
            await ctrl("/show", 1200)
          },
        })
      })
    }

    if (ctx.tool?.transform) {
      await ctx.tool.transform((editor) => {
        editor.add({
          name: "dictate",
          description:
            "Control the local dictate app (no-key voice typing via Chrome Web Speech). Actions: toggle (start/stop listening), start, stop, state, show, quit.",
          input: {
            type: "object",
            properties: {
              action: {
                type: "string",
                enum: ["toggle", "start", "stop", "state", "show", "quit"],
                description: "toggle = start or stop listening; state = current status",
              },
            },
            required: ["action"],
            additionalProperties: false,
          },
          options: { codemode: false },
          execute: async (input: { action?: string }) => {
            const action = (input?.action || "state").toLowerCase()
            if (action === "state") {
              const s = await getState(900)
              return { content: s ? JSON.stringify(s) : JSON.stringify({ error: "app not running" }) }
            }
            if (action === "quit") {
              await ctrl("/quit", 1500)
              return { content: "dictate: quit requested" }
            }
            const { state, error } = await ensureApp(ctx)
            if (error) return { content: `dictate: ${error}` }
            if (action === "show") {
              await ctrl("/show", 1200)
              return { content: summarize(state) }
            }
            const path = action === "toggle" ? "/toggle" : action === "start" ? "/start" : action === "stop" ? "/stop" : ""
            if (!path) return { content: `dictate: unknown action ${action}` }
            await ctrl(path, 1500)
            await new Promise((r) => setTimeout(r, 250))
            const after = await getState(900)
            return { content: summarize(after ?? state) }
          },
        })
      })
    }
  },
}

export default dictatePlugin
