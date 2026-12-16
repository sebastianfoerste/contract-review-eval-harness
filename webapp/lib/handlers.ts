import { assertSameOrigin, cleanLabel, json } from "./guard";
import { isCaseName, readSample } from "./samples";
import { ScoreError, scoreReview, type ScorePayload } from "./score";
import { countRuns, getOwnedRun, listRuns, MAX_RUNS, saveRun } from "./runs";

export type IdentityResult = {
  verified: boolean;
  reason?: string;
  sub?: string;
  name?: string;
  kind?: string;
  simulated?: boolean;
  stage?: string;
};

export type GetIdentity = (request: Request) => Promise<IdentityResult>;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function viewer(identity: IdentityResult): { sub: string; stage: string } | null {
  if (!identity.verified || !identity.sub) return null;
  if (identity.kind !== "person" && identity.kind !== "key") return null;
  return { sub: identity.sub, stage: identity.stage === "preview" ? "preview" : "production" };
}

async function readJson(request: Request): Promise<{ body: unknown } | Response> {
  const declared = Number(request.headers.get("content-length") ?? "0");
  if (Number.isFinite(declared) && declared > 1_100_000) {
    return json({ error: "The review is larger than 1 MB." }, 413);
  }
  try {
    return { body: await request.json() };
  } catch {
    return json({ error: "The request was not valid JSON." }, 400);
  }
}

export async function postScore(
  request: Request,
  deps: { getIdentity: GetIdentity; scoreReview?: typeof scoreReview } = { getIdentity: async () => ({ verified: false }) },
): Promise<Response> {
  const denied = assertSameOrigin(request);
  if (denied) return denied;
  const parsed = await readJson(request);
  if (parsed instanceof Response) return parsed;
  const body = parsed.body;
  if (!body || typeof body !== "object") return json({ error: "The request was not a JSON object." }, 400);
  const record = body as { reviewText?: unknown; case?: unknown; aliasMode?: unknown; label?: unknown };
  if (typeof record.reviewText !== "string" || record.reviewText.length === 0) {
    return json({ error: "Paste a review, or load a sample, before scoring." }, 400);
  }
  if (record.reviewText.length > 1_000_000) return json({ error: "The review is larger than 1 MB." }, 413);
  if (typeof record.case !== "string" || !isCaseName(record.case)) {
    return json({ error: "Choose a bundled case: nda, saas or dpa." }, 400);
  }
  const aliasMode = record.aliasMode === undefined ? "on" : record.aliasMode;
  if (aliasMode !== "on" && aliasMode !== "off") {
    return json({ error: "aliasMode must be on or off." }, 400);
  }
  const score = deps.scoreReview ?? scoreReview;
  let scored: ScorePayload;
  try {
    scored = await score(record.reviewText, record.case, aliasMode);
  } catch (error) {
    if (error instanceof ScoreError) return json({ error: error.message }, error.status);
    return json({ error: "The review could not be scored." }, 500);
  }
  const identity = await deps.getIdentity(request);
  const owner = viewer(identity);
  if (!owner) {
    return json({ ...scored, saved: false, runId: null, reason: "signed_out" });
  }
  if ((await countRuns(owner.sub, owner.stage)) >= MAX_RUNS) {
    return json({ ...scored, saved: false, runId: null, reason: "history_full" });
  }
  const label = cleanLabel(record.label) || "Pasted review";
  const run = await saveRun(owner.sub, owner.stage, scored, label);
  return json({ ...scored, saved: true, runId: run.id, reason: null });
}

export async function getRuns(request: Request, getIdentity: GetIdentity): Promise<Response> {
  const identity = await getIdentity(request);
  const owner = viewer(identity);
  if (!owner) return json({ error: "Sign in to see saved runs." }, 401);
  const runs = await listRuns(owner.sub, owner.stage);
  return json({
    runs: runs.map((run) => ({
      id: run.id,
      caseName: run.caseName,
      label: run.label,
      aliasMode: run.aliasMode,
      decision: run.decision,
      clauseF1: run.clauseF1,
      citationGrounding: run.citationGrounding,
      hallucinationCount: run.hallucinationCount,
      blockerCount: run.blockerCount,
      reviewItemCount: run.reviewItemCount,
      createdAt: run.createdAt,
    })),
  });
}

export async function getRun(request: Request, id: string, getIdentity: GetIdentity): Promise<Response> {
  const identity = await getIdentity(request);
  const owner = viewer(identity);
  if (!owner) return json({ error: "Sign in to see saved runs." }, 401);
  if (!UUID.test(id)) return json({ error: "No saved run with that id." }, 404);
  const run = await getOwnedRun(owner.sub, owner.stage, id.toLowerCase());
  if (!run) return json({ error: "No saved run with that id." }, 404);
  return json({
    run: {
      id: run.id,
      caseName: run.caseName,
      label: run.label,
      aliasMode: run.aliasMode,
      decision: run.decision,
      note: run.note,
      clauseF1: run.clauseF1,
      riskPrecision: run.riskPrecision,
      riskRecall: run.riskRecall,
      riskSeverityAccuracy: run.riskSeverityAccuracy,
      citationGrounding: run.citationGrounding,
      citationGrounded: run.citationGrounded,
      citationTotal: run.citationTotal,
      hallucinationCount: run.hallucinationCount,
      blockers: run.blockers,
      reviewItems: run.reviewItems,
      createdAt: run.createdAt,
    },
  });
}

export async function getMe(request: Request, getIdentity: GetIdentity): Promise<Response> {
  const identity = await getIdentity(request);
  if (!viewer(identity)) return json({ signedIn: false });
  return json({
    signedIn: true,
    name: identity.name ?? "",
    simulated: identity.simulated === true,
    kind: identity.kind,
  });
}

export async function getSample(caseName: string): Promise<Response> {
  if (!isCaseName(caseName)) return json({ error: "Choose a bundled case: nda, saas or dpa." }, 400);
  const text = await readSample(caseName);
  return new Response(text, {
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "public, max-age=300",
    },
  });
}
