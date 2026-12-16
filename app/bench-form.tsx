"use client";

import { useEffect, useRef, useState } from "react";

const CASES = [
  { id: "nda", name: "Mutual NDA", summary: "Synthetic mutual non-disclosure agreement." },
  { id: "saas", name: "SaaS subscription", summary: "Synthetic software subscription agreement." },
  { id: "dpa", name: "Data processing agreement", summary: "Synthetic processing terms." },
] as const;

type CaseId = (typeof CASES)[number]["id"];

type ScoreBody = {
  result?: {
    decision: string;
    blockers?: string[];
    review_items?: string[];
    scores: Record<string, unknown>;
    policy?: string;
    alias_mode?: string;
  };
  note?: string;
  requirements?: Record<string, string>;
  saved?: boolean;
  runId?: string | null;
  reason?: string | null;
  error?: string;
};

function decisionLabel(decision: string): string {
  if (decision === "HUMAN_REVIEW_REQUIRED") return "Human review required";
  if (decision === "PILOT_ELIGIBLE") return "Pilot eligible";
  if (decision === "REJECT") return "Reject";
  return decision;
}

function decisionClass(decision: string): string {
  if (decision === "HUMAN_REVIEW_REQUIRED") return "human";
  if (decision === "PILOT_ELIGIBLE") return "pilot";
  if (decision === "REJECT") return "reject";
  return "";
}

function metric(scores: Record<string, unknown>, key: string): string {
  const value = Number(scores[key]);
  return Number.isFinite(value) ? value.toFixed(2) : "—";
}

function grounding(scores: Record<string, unknown>): string {
  const grounded = Number(scores.citation_grounded);
  const total = Number(scores.citation_total);
  const rate = Number(scores.citation_grounding);
  if (!Number.isFinite(grounded) || !Number.isFinite(total) || !Number.isFinite(rate)) return "—";
  return `${grounded}/${total} · ${rate.toFixed(2)}`;
}

export function BenchForm() {
  const [caseId, setCaseId] = useState<CaseId>("nda");
  const [reviewText, setReviewText] = useState("");
  const [aliases, setAliases] = useState(true);
  const [label, setLabel] = useState("Bundled stub");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [score, setScore] = useState<ScoreBody | null>(null);
  const [sampleNonce, setSampleNonce] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const selected = CASES.find((item) => item.id === caseId) ?? CASES[0];

  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/samples?case=${caseId}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("The sample could not be loaded.");
        setReviewText(await response.text());
        setLabel("Bundled stub");
        setScore(null);
        setError("");
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("The sample could not be loaded.");
      });
    return () => controller.abort();
  }, [caseId, sampleNonce]);

  useEffect(() => {
    if (score?.result) heading.current?.focus();
  }, [score]);

  async function onScore() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/score", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          reviewText,
          case: caseId,
          aliasMode: aliases ? "on" : "off",
          label,
        }),
      });
      const body = (await response.json()) as ScoreBody;
      if (!response.ok || !body.result) {
        setScore(null);
        setError(body.error || "The review could not be scored.");
        return;
      }
      setScore(body);
    } catch {
      setScore(null);
      setError("The review could not be scored.");
    } finally {
      setBusy(false);
    }
  }

  const result = score?.result;
  const requirements = score?.requirements ?? {};
  const savedNote = !score
    ? ""
    : score.saved
      ? "Saved to your history."
      : score.reason === "history_full"
        ? "Not saved. This viewer's history is full."
        : "Not saved. Sign in with Grok Bot to keep this run.";

  return (
    <div className="workspace">
      <section className="sheet" aria-labelledby="draft-heading">
        <p className="eyebrow">Review under test</p>
        <h1 id="draft-heading">Score a review</h1>
        <p className="lede">
          Paste the JSON your tool produced, or load the bundled sample. The bench scores it against the answer set for that contract.
        </p>
        <label className="field">
          <span>Contract</span>
          <select id="case" value={caseId} onChange={(event) => setCaseId(event.target.value as CaseId)}>
            {CASES.map((item) => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
        </label>
        <p className="hint">{selected.summary}</p>
        <label className="field">
          <span>Label for the history</span>
          <input type="text" value={label} maxLength={80} onChange={(event) => setLabel(event.target.value)} />
        </label>
        <label className="check">
          <input
            id="aliases"
            type="checkbox"
            checked={aliases}
            onChange={(event) => setAliases(event.target.checked)}
          />
          Apply the answer set&apos;s declared clause aliases
        </label>
        <label className="field">
          <span>Review JSON</span>
          <textarea
            id="review"
            value={reviewText}
            spellCheck={false}
            onChange={(event) => setReviewText(event.target.value)}
          />
        </label>
        <div className="row">
          <button className="secondary" id="load-sample" type="button" onClick={() => setSampleNonce((value) => value + 1)}>
            Load bundled sample
          </button>
          <button className="primary" id="score" type="button" onClick={onScore} disabled={busy || reviewText.trim() === ""}>
            {busy ? "Scoring…" : "Score review"}
          </button>
        </div>
        {error ? <p className="error" role="alert">{error}</p> : null}
      </section>
      <section className="sheet" aria-labelledby="score-heading" aria-busy={busy}>
        <p className="eyebrow">Scorecard</p>
        <h2 id="score-heading" tabIndex={-1} ref={heading}>Result</h2>
        {!result ? (
          <p className="quiet">Load a sample or paste a review, then score it. The bundled stub is deliberately imperfect: it includes one fabricated citation.</p>
        ) : (
          <>
            <p className={`stamp ${decisionClass(result.decision)}`} id="decision">{decisionLabel(result.decision)}</p>
            <p>{score?.note}</p>
            {result.policy ? <p className="hint">Policy {result.policy}</p> : null}
            <div className="metrics" aria-label="Scores">
              <div><strong id="clause-f1">{metric(result.scores, "clause_f1")}</strong><span>Clause F1</span></div>
              <div><strong>{metric(result.scores, "clause_precision")} / {metric(result.scores, "clause_recall")}</strong><span>Clause precision / recall</span></div>
              <div><strong>{metric(result.scores, "risk_precision")}</strong><span>Risk precision</span></div>
              <div><strong>{metric(result.scores, "risk_severity_accuracy")}</strong><span>Severity accuracy</span></div>
              <div><strong>{grounding(result.scores)}</strong><span>Grounded citations</span></div>
              <div><strong>{metric(result.scores, "hallucination_count")}</strong><span>Hallucinations</span></div>
            </div>
            <h3>Blockers</h3>
            <FindingList items={result.blockers ?? []} requirements={requirements} empty="No blockers." />
            <h3>Review items</h3>
            <FindingList items={result.review_items ?? []} requirements={requirements} empty="No review items." />
            <p className="hint">
              {savedNote} {score?.saved ? <a href="/history">Compare runs</a> : null}
            </p>
          </>
        )}
      </section>
    </div>
  );
}

function FindingList({
  items,
  requirements,
  empty,
}: {
  items: string[];
  requirements: Record<string, string>;
  empty: string;
}) {
  if (items.length === 0) return <p className="quiet">{empty}</p>;
  return (
    <ul className="codes">
      {items.map((item) => (
        <li key={item}>
          <strong>{item}</strong>
          {requirements[item] ? ` — ${requirements[item]}` : null}
        </li>
      ))}
    </ul>
  );
}
