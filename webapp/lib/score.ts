import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";

import { repoRoot } from "./root";

export class ScoreError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export type ScorePayload = {
  result: {
    decision: string;
    blockers: string[];
    review_items: string[];
    scores: Record<string, unknown>;
    case: string;
    alias_mode: string;
    policy?: string;
    [key: string]: unknown;
  };
  note: string;
  requirements: Record<string, string>;
};

type Engine = "python" | "pyodide";
type PyodideRuntime = {
  FS: {
    mkdir: (dir: string) => void;
    writeFile: (file: string, data: Uint8Array | string) => void;
  };
  globals: { set: (key: string, value: string) => void; delete: (key: string) => void };
  loadPackage: (names: string | string[]) => Promise<void>;
  runPythonAsync: (code: string) => Promise<unknown>;
};

const state = globalThis as unknown as {
  scoreEngine?: Engine;
  pyodide?: Promise<PyodideRuntime>;
  scoreTail?: Promise<unknown>;
  scorePending?: number;
};

const MAX_PENDING = 4;

function pythonInvocation(scriptArgs: string[]): { command: string; args: string[] } {
  const venv = path.join(repoRoot(), ".venv", "bin", "python");
  if (existsSync(venv)) return { command: venv, args: scriptArgs };
  return { command: "uv", args: ["run", "python", ...scriptArgs] };
}

function exec(
  command: string,
  args: string[],
  stdin: string | null,
  timeoutMs: number,
): Promise<{ code: number; stdout: string }> {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { cwd: repoRoot() });
    const out: Buffer[] = [];
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
      reject(new Error("timeout"));
    }, timeoutMs);
    child.stdout.on("data", (chunk: Buffer) => out.push(chunk));
    child.stderr.on("data", () => undefined);
    child.on("error", (error) => {
      clearTimeout(timer);
      reject(error);
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      resolve({ code: code ?? 1, stdout: Buffer.concat(out).toString("utf8") });
    });
    child.stdin.end(stdin ?? "");
  });
}

async function pythonAvailable(): Promise<boolean> {
  const run = pythonInvocation(["-c", "import contract_eval.cli"]);
  try {
    const result = await exec(run.command, run.args, null, 30_000);
    return result.code === 0;
  } catch {
    return false;
  }
}

async function engine(): Promise<Engine> {
  if (process.env.SCORE_ENGINE === "pyodide" || process.env.SCORE_ENGINE === "python") {
    return process.env.SCORE_ENGINE;
  }
  if (!state.scoreEngine) {
    state.scoreEngine = (await pythonAvailable()) ? "python" : "pyodide";
  }
  return state.scoreEngine;
}

function parseScore(stdout: string): ScorePayload {
  let parsed: unknown;
  try {
    parsed = JSON.parse(stdout);
  } catch {
    throw new ScoreError(500, "The review could not be scored.");
  }
  if (!parsed || typeof parsed !== "object") throw new ScoreError(500, "The review could not be scored.");
  const record = parsed as { error?: unknown; result?: unknown; note?: unknown; requirements?: unknown };
  if (typeof record.error === "string") {
    const message = record.error.includes("Traceback")
      ? "The review could not be scored."
      : record.error.slice(0, 2000);
    throw new ScoreError(400, message);
  }
  if (!record.result || typeof record.result !== "object") {
    throw new ScoreError(500, "The review could not be scored.");
  }
  const result = record.result as ScorePayload["result"];
  if (typeof result.decision !== "string" || !result.scores || typeof result.scores !== "object") {
    throw new ScoreError(500, "The review could not be scored.");
  }
  const requirements: Record<string, string> = {};
  if (record.requirements && typeof record.requirements === "object") {
    for (const [key, value] of Object.entries(record.requirements)) {
      if (typeof value === "string") requirements[key] = value;
    }
  }
  return {
    result,
    note: typeof record.note === "string" ? record.note : "",
    requirements,
  };
}

async function scoreWithPython(reviewText: string, caseName: string, aliasMode: string): Promise<ScorePayload> {
  const run = pythonInvocation([path.join("webapp", "bridge_main.py")]);
  let result: { code: number; stdout: string };
  try {
    result = await exec(
      run.command,
      run.args,
      JSON.stringify({ review_text: reviewText, case: caseName, alias_mode: aliasMode }),
      30_000,
    );
  } catch {
    throw new ScoreError(500, "The review could not be scored.");
  }
  if (result.code !== 0 && result.stdout.trim() === "") {
    throw new ScoreError(500, "The review could not be scored.");
  }
  return parseScore(result.stdout);
}

function ensureDir(runtime: PyodideRuntime, dir: string): void {
  const parts = dir.split("/").filter(Boolean);
  let current = "";
  for (const part of parts) {
    current += `/${part}`;
    try {
      runtime.FS.mkdir(current);
    } catch {
      // The directory already exists.
    }
  }
}

async function mountTree(runtime: PyodideRuntime, hostDir: string, virtDir: string): Promise<void> {
  ensureDir(runtime, virtDir);
  const entries = await readdir(hostDir, { withFileTypes: true });
  for (const entry of entries) {
    if (entry.name === "__pycache__" || entry.name.endsWith(".pyc")) continue;
    const host = path.join(hostDir, entry.name);
    const virt = `${virtDir}/${entry.name}`;
    if (entry.isDirectory()) await mountTree(runtime, host, virt);
    else if (entry.isFile()) runtime.FS.writeFile(virt, new Uint8Array(await readFile(host)));
  }
}

async function loadPyodideRuntime(): Promise<PyodideRuntime> {
  state.pyodide ??= (async () => {
    const root = repoRoot();
    const { loadPyodide } = await import("pyodide");
    const runtime = (await loadPyodide({
      packageCacheDir: path.join(root, "webapp", "vendor", "pyodide"),
    })) as unknown as PyodideRuntime;
    await runtime.loadPackage("pydantic");
    await mountTree(runtime, path.join(root, "src", "contract_eval"), "/pkg/src/contract_eval");
    await mountTree(runtime, path.join(root, "data"), "/pkg/data");
    await mountTree(runtime, path.join(root, "expected"), "/pkg/expected");
    await mountTree(runtime, path.join(root, "fixtures"), "/pkg/fixtures");
    runtime.FS.writeFile("/pkg/pyproject.toml", '[project]\nname = "contract-eval"\nversion = "0.0.0"\n');
    await runtime.runPythonAsync("import sys\nsys.path.insert(0, '/pkg/src')");
    await runtime.runPythonAsync(await readFile(path.join(root, "webapp", "bridge.py"), "utf8"));
    return runtime;
  })().catch((error: unknown) => {
    state.pyodide = undefined;
    throw error;
  });
  return state.pyodide;
}

async function scoreWithPyodide(reviewText: string, caseName: string, aliasMode: string): Promise<ScorePayload> {
  let runtime: PyodideRuntime;
  try {
    runtime = await loadPyodideRuntime();
  } catch {
    throw new ScoreError(500, "The review could not be scored.");
  }
  runtime.globals.set("review_text", reviewText);
  runtime.globals.set("review_case", caseName);
  runtime.globals.set("review_aliases", aliasMode);
  try {
    const raw = await runtime.runPythonAsync(
      "import json\njson.dumps(score_document(review_text, review_case, review_aliases))",
    );
    if (typeof raw !== "string") throw new ScoreError(500, "The review could not be scored.");
    return parseScore(raw);
  } catch (error) {
    if (error instanceof ScoreError) throw error;
    throw new ScoreError(500, "The review could not be scored.");
  } finally {
    runtime.globals.delete("review_text");
    runtime.globals.delete("review_case");
    runtime.globals.delete("review_aliases");
  }
}

function exclusive<T>(job: () => Promise<T>): Promise<T> {
  const previous = state.scoreTail ?? Promise.resolve();
  const run = previous.then(job, job);
  state.scoreTail = run.then(
    () => undefined,
    () => undefined,
  );
  return run;
}

export async function scoreReview(reviewText: string, caseName: string, aliasMode: string): Promise<ScorePayload> {
  if ((state.scorePending ?? 0) >= MAX_PENDING) {
    throw new ScoreError(429, "The bench is busy. Try again in a moment.");
  }
  state.scorePending = (state.scorePending ?? 0) + 1;
  try {
    return await exclusive(async () => {
      const chosen = await engine();
      if (chosen === "python") return scoreWithPython(reviewText, caseName, aliasMode);
      return scoreWithPyodide(reviewText, caseName, aliasMode);
    });
  } finally {
    state.scorePending = (state.scorePending ?? 1) - 1;
  }
}
