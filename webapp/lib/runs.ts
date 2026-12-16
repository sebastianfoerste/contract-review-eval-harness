import { randomUUID } from "node:crypto";

import { sql } from "./db";
import type { ScorePayload } from "./score";

export const MAX_RUNS = 500;

export type StoredRun = {
  id: string;
  caseName: string;
  label: string;
  aliasMode: string;
  decision: string;
  note: string;
  clauseF1: number;
  riskPrecision: number;
  riskRecall: number;
  riskSeverityAccuracy: number;
  citationGrounding: number;
  citationGrounded: number;
  citationTotal: number;
  hallucinationCount: number;
  blockerCount: number;
  reviewItemCount: number;
  blockers: string[];
  reviewItems: string[];
  createdAt: string;
};

type Row = {
  id: string;
  case_name: string;
  label: string;
  alias_mode: string;
  decision: string;
  note: string;
  clause_f1: number | string;
  risk_precision: number | string;
  risk_recall: number | string;
  risk_severity_accuracy: number | string;
  citation_grounding: number | string;
  citation_grounded: number | string;
  citation_total: number | string;
  hallucination_count: number | string;
  blocker_count: number | string;
  review_item_count: number | string;
  result_json?: string;
  created_at: Date | string;
};

const LIST_COLUMNS = `id, case_name, label, alias_mode, decision, note, clause_f1, risk_precision,
  risk_recall, risk_severity_accuracy, citation_grounding, citation_grounded, citation_total,
  hallucination_count, blocker_count, review_item_count, created_at`;

function num(value: number | string): number {
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function iso(value: Date | string): string {
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toISOString();
}

function strings(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function toRun(row: Row, resultJson?: string): StoredRun {
  let blockers: string[] = [];
  let reviewItems: string[] = [];
  if (resultJson) {
    try {
      const parsed = JSON.parse(resultJson) as { blockers?: unknown; review_items?: unknown };
      blockers = strings(parsed.blockers);
      reviewItems = strings(parsed.review_items);
    } catch {
      blockers = [];
      reviewItems = [];
    }
  }
  return {
    id: row.id,
    caseName: row.case_name,
    label: row.label,
    aliasMode: row.alias_mode,
    decision: row.decision,
    note: row.note,
    clauseF1: num(row.clause_f1),
    riskPrecision: num(row.risk_precision),
    riskRecall: num(row.risk_recall),
    riskSeverityAccuracy: num(row.risk_severity_accuracy),
    citationGrounding: num(row.citation_grounding),
    citationGrounded: num(row.citation_grounded),
    citationTotal: num(row.citation_total),
    hallucinationCount: num(row.hallucination_count),
    blockerCount: num(row.blocker_count),
    reviewItemCount: num(row.review_item_count),
    blockers,
    reviewItems,
    createdAt: iso(row.created_at),
  };
}

export async function countRuns(owner: string, stage: string): Promise<number> {
  const rows = await sql<{ count: number | string }>(
    "select count(*)::int as count from scoring_runs where owner = $1 and stage = $2",
    [owner, stage],
  );
  return num(rows[0]?.count ?? 0);
}

export async function saveRun(
  owner: string,
  stage: string,
  scored: ScorePayload,
  label: string,
): Promise<StoredRun> {
  const scores = scored.result.scores;
  const id = randomUUID();
  const rows = await sql<Row>(
    `insert into scoring_runs (
      id, owner, stage, case_name, label, alias_mode, decision, note,
      clause_f1, risk_precision, risk_recall, risk_severity_accuracy,
      citation_grounding, citation_grounded, citation_total, hallucination_count,
      blocker_count, review_item_count, result_json
    ) values (
      $1, $2, $3, $4, $5, $6, $7, $8,
      $9, $10, $11, $12,
      $13, $14, $15, $16,
      $17, $18, $19
    ) returning ${LIST_COLUMNS}`,
    [
      id,
      owner,
      stage,
      typeof scored.result.case === "string" ? scored.result.case : "",
      label,
      typeof scored.result.alias_mode === "string" ? scored.result.alias_mode : "on",
      scored.result.decision,
      scored.note.slice(0, 1000),
      num(scores.clause_f1 as number | string),
      num(scores.risk_precision as number | string),
      num(scores.risk_recall as number | string),
      num(scores.risk_severity_accuracy as number | string),
      num(scores.citation_grounding as number | string),
      num(scores.citation_grounded as number | string),
      num(scores.citation_total as number | string),
      num(scores.hallucination_count as number | string),
      strings(scored.result.blockers).length,
      strings(scored.result.review_items).length,
      JSON.stringify(scored.result),
    ],
  );
  const run = toRun(rows[0]);
  run.blockers = strings(scored.result.blockers);
  run.reviewItems = strings(scored.result.review_items);
  return run;
}

export async function listRuns(owner: string, stage: string): Promise<StoredRun[]> {
  const rows = await sql<Row>(
    `select ${LIST_COLUMNS} from scoring_runs
     where owner = $1 and stage = $2
     order by created_at desc, id desc
     limit 100`,
    [owner, stage],
  );
  return rows.map((row) => toRun(row));
}

export async function getOwnedRun(owner: string, stage: string, id: string): Promise<StoredRun | null> {
  const rows = await sql<Row>(
    `select ${LIST_COLUMNS}, result_json from scoring_runs
     where id = $1 and owner = $2 and stage = $3`,
    [id, owner, stage],
  );
  const row = rows[0];
  if (!row) return null;
  return toRun(row, row.result_json);
}
