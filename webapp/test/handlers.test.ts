import assert from "node:assert/strict";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import type { GetIdentity, IdentityResult } from "../lib/handlers.ts";
import type { ScorePayload } from "../lib/score.ts";

process.env.PGLITE_DATA_DIR = mkdtempSync(path.join(tmpdir(), "review-bench-"));
process.env.NODE_ENV = "test";
delete process.env.DATABASE_URL;
delete process.env.CURSOR_APP_ID;
delete process.env.SCORE_ENGINE;

const { postScore, getRuns, getRun, getMe, getSample } = await import("../lib/handlers.ts");
const { saveRun, MAX_RUNS } = await import("../lib/runs.ts");
const { withDeltas, formatDelta } = await import("../lib/compare.ts");

const nda = readFileSync("fixtures/nda_stub.json", "utf8");
const fabricated = "notices shall be deemed received three business days after posting";

function viewer(sub: string, stage = "production"): GetIdentity {
  return async () => ({
    verified: true,
    sub,
    name: "Dev Viewer",
    kind: "person",
    simulated: true,
    stage,
  });
}

const signedOut: GetIdentity = async () => ({ verified: false, reason: "missing_header" });

function post(body: unknown, headers: Record<string, string> = { "sec-fetch-site": "same-origin" }): Request {
  return new Request("http://127.0.0.1/api/score", {
    method: "POST",
    headers: { "content-type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
}

function stubBody(label = "Bundled stub") {
  return { reviewText: nda, case: "nda", aliasMode: "on", label };
}

test("a cross-origin score is refused and stores nothing", async () => {
  const response = await postScore(post(stubBody(), {}), { getIdentity: viewer("user:csrf") });
  assert.equal(response.status, 403);
  const list = await getRuns(new Request("http://127.0.0.1/api/runs"), viewer("user:csrf"));
  assert.deepEqual((await list.json()).runs, []);
});

test("the NDA sample matches the fixture and a path is not a case", async () => {
  const sample = await getSample("nda");
  assert.equal(sample.status, 200);
  assert.equal(await sample.text(), nda);
  assert.equal((await getSample("../fixtures/nda_stub")).status, 400);
});

test("a signed-out score is the real NDA result and is not stored", async () => {
  const response = await postScore(post(stubBody()), { getIdentity: signedOut });
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.result.decision, "REJECT");
  assert.equal(body.result.scores.hallucination_count, 1);
  assert.equal(body.result.scores.citation_grounded, 8);
  assert.equal(body.result.scores.citation_total, 9);
  assert.equal(Number(body.result.scores.clause_f1).toFixed(2), "0.96");
  assert.equal(body.saved, false);
  assert.equal(body.runId, null);
  assert.equal(JSON.stringify(body).includes(fabricated), false);
  assert.equal((await getRuns(new Request("http://127.0.0.1/api/runs"), signedOut)).status, 401);
});

test("a signed-in run is saved, listed, and hidden from another viewer", async () => {
  const response = await postScore(post(stubBody("NDA stub")), { getIdentity: viewer("user:owner") });
  const body = await response.json();
  assert.equal(body.saved, true);
  assert.equal(body.result.decision, "REJECT");
  const listed = await getRuns(new Request("http://127.0.0.1/api/runs"), viewer("user:owner"));
  const runs = (await listed.json()).runs;
  assert.equal(runs.length, 1);
  assert.equal(runs[0].id, body.runId);
  assert.equal(runs[0].label, "NDA stub");
  assert.equal(runs[0].decision, "REJECT");
  assert.equal(Number(runs[0].clauseF1).toFixed(2), "0.96");

  const other = await getRun(new Request("http://127.0.0.1/api/runs/" + body.runId), body.runId, viewer("user:other"));
  assert.equal(other.status, 404);
  const own = await getRun(new Request("http://127.0.0.1/api/runs/" + body.runId), body.runId, viewer("user:owner"));
  assert.equal(own.status, 200);
  const detail = await own.json();
  assert.equal(detail.run.hallucinationCount, 1);
  assert.equal(JSON.stringify(detail).includes(fabricated), false);
  assert.equal(JSON.stringify(detail).includes("user:owner"), false);
});

test("preview runs stay out of the production history", async () => {
  await postScore(post(stubBody("preview")), { getIdentity: viewer("user:stage", "preview") });
  const production = await getRuns(new Request("http://127.0.0.1/api/runs"), viewer("user:stage", "production"));
  assert.deepEqual((await production.json()).runs, []);
  const preview = await getRuns(new Request("http://127.0.0.1/api/runs"), viewer("user:stage", "preview"));
  assert.equal((await preview.json()).runs.length, 1);
});

test("a label is stored as data", async () => {
  const label = "note'; drop table scoring_runs;--";
  const response = await postScore(post(stubBody(label)), { getIdentity: viewer("user:quote") });
  assert.equal(response.status, 200);
  const listed = await getRuns(new Request("http://127.0.0.1/api/runs"), viewer("user:quote"));
  assert.equal((await listed.json()).runs[0].label, label);
});

test("an invalid review is refused without a traceback", async () => {
  const response = await postScore(post({ reviewText: "{", case: "nda" }), { getIdentity: viewer("user:bad") });
  assert.equal(response.status, 400);
  const text = await response.text();
  assert.equal(text.includes("Traceback"), false);
});

test("history stops at the cap and still returns the score", async () => {
  const filler: ScorePayload = {
    result: {
      decision: "REJECT",
      blockers: ["unsupported_citation_detected"],
      review_items: [],
      scores: {
        clause_f1: 0.5,
        risk_precision: 0.5,
        risk_recall: 0.5,
        risk_severity_accuracy: 0.5,
        citation_grounding: 0.5,
        citation_grounded: 1,
        citation_total: 2,
        hallucination_count: 1,
      },
      case: "nda",
      alias_mode: "on",
    },
    note: "filler",
    requirements: {},
  };
  for (let index = 0; index < MAX_RUNS; index += 1) {
    await saveRun("user:cap", "production", filler, "filler");
  }
  const response = await postScore(post(stubBody()), { getIdentity: viewer("user:cap") });
  const body = await response.json();
  assert.equal(response.status, 200);
  assert.equal(body.saved, false);
  assert.equal(body.reason, "history_full");
  assert.equal(body.result.decision, "REJECT");
});

test("session payload names the viewer and not the subject", async () => {
  const response = await getMe(new Request("http://127.0.0.1/api/me"), viewer("user:secret-sub"));
  const body = (await response.json()) as IdentityResult & { signedIn: boolean };
  assert.equal(body.signedIn, true);
  assert.equal(body.name, "Dev Viewer");
  assert.equal(JSON.stringify(body).includes("secret-sub"), false);
  assert.equal(JSON.stringify(body).includes("token"), false);
});

test("clause F1 change is measured against the previous run of the same contract", () => {
  const runs = withDeltas([
    {
      id: "new",
      caseName: "nda",
      label: "",
      decision: "REJECT",
      clauseF1: 0.75,
      citationGrounding: 0.89,
      hallucinationCount: 1,
      createdAt: "2026-02-02T00:00:00.000Z",
    },
    {
      id: "saas",
      caseName: "saas",
      label: "",
      decision: "REJECT",
      clauseF1: 0.25,
      citationGrounding: 0,
      hallucinationCount: 0,
      createdAt: "2026-02-01T12:00:00.000Z",
    },
    {
      id: "old",
      caseName: "nda",
      label: "",
      decision: "REJECT",
      clauseF1: 0.25,
      citationGrounding: 0.5,
      hallucinationCount: 1,
      createdAt: "2026-02-01T00:00:00.000Z",
    },
  ]);
  assert.equal(runs.find((run) => run.id === "old")?.clauseF1Delta, null);
  assert.equal(runs.find((run) => run.id === "new")?.clauseF1Delta, 0.5);
  assert.equal(runs.find((run) => run.id === "saas")?.clauseF1Delta, null);
  assert.equal(formatDelta(0.5), "+0.50");
  assert.equal(formatDelta(-0.1), "-0.10");
  assert.equal(formatDelta(null), "—");
});
