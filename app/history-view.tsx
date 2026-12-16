"use client";

import { useEffect, useState } from "react";

import { formatDelta, formatScore, series, withDeltas, type RunSummary } from "../webapp/lib/compare";

const CASES = [
  { id: "all", name: "All contracts" },
  { id: "nda", name: "Mutual NDA" },
  { id: "saas", name: "SaaS subscription" },
  { id: "dpa", name: "Data processing agreement" },
] as const;

function decisionLabel(decision: string): string {
  if (decision === "HUMAN_REVIEW_REQUIRED") return "Human review";
  if (decision === "PILOT_ELIGIBLE") return "Pilot eligible";
  if (decision === "REJECT") return "Reject";
  return decision;
}

function Trend({ runs }: { runs: RunSummary[] }) {
  if (runs.length < 2) {
    return <p className="quiet">Score this case again to draw the comparison.</p>;
  }
  const width = 320;
  const height = 88;
  const pad = 8;
  const values = runs.map((run) => run.clauseF1);
  const min = Math.min(...values, 0);
  const max = Math.max(...values, 1);
  const span = max - min || 1;
  const coords = runs.map((run, index) => {
    const x = pad + (index * (width - pad * 2)) / (runs.length - 1);
    const y = height - pad - ((run.clauseF1 - min) / span) * (height - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const first = runs[0];
  const last = runs[runs.length - 1];
  const label = `Clause F1 from ${formatScore(first.clauseF1)} to ${formatScore(last.clauseF1)} across ${runs.length} runs.`;
  return (
    <svg className="trend" role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`}>
      <polyline fill="none" stroke="currentColor" strokeWidth="2" points={coords.join(" ")} />
    </svg>
  );
}

export function HistoryView() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [signedOut, setSignedOut] = useState(false);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<(typeof CASES)[number]["id"]>("all");

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/runs", { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        if (response.status === 401) {
          setSignedOut(true);
          setRuns([]);
          return;
        }
        if (!response.ok) throw new Error("The history could not be loaded.");
        const body = (await response.json()) as { runs: RunSummary[] };
        setRuns(body.runs);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("The history could not be loaded.");
      });
    return () => controller.abort();
  }, []);

  const compared = withDeltas(runs ?? []);
  const visible = filter === "all" ? compared : compared.filter((run) => run.caseName === filter);
  const chartCases = filter === "all" ? ["nda", "saas", "dpa"] : [filter];

  return (
    <section className="sheet" aria-labelledby="history-heading">
      <p className="eyebrow">Saved runs</p>
      <h1 id="history-heading">Compare scores over time</h1>
      <p className="lede">
        Each row is one scoring run for this viewer. The change is clause F1 against the previous run of the same contract. The review text is not stored.
      </p>
      {signedOut ? (
        <p>Sign in with Grok Bot to keep runs. Scoring on the bench still works without an account.</p>
      ) : null}
      {error ? <p className="error" role="alert">{error}</p> : null}
      {runs === null && !error ? <p className="quiet">Loading saved runs…</p> : null}
      {runs && !signedOut ? (
        <>
          <label className="field">
            <span>Contract</span>
            <select id="history-case" value={filter} onChange={(event) => setFilter(event.target.value as (typeof CASES)[number]["id"])}>
              {CASES.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          {chartCases.map((caseName) => {
            const points = series(runs, caseName);
            if (points.length === 0) return null;
            return (
              <div className="case-block" key={caseName}>
                <h2>{CASES.find((item) => item.id === caseName)?.name ?? caseName}</h2>
                <Trend runs={points} />
              </div>
            );
          })}
          {visible.length === 0 ? (
            <p className="quiet">No saved runs yet. Score a sample while signed in and it will show up here.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">When</th>
                    <th scope="col">Contract</th>
                    <th scope="col">Label</th>
                    <th scope="col">Decision</th>
                    <th scope="col">Clause F1</th>
                    <th scope="col">Change</th>
                    <th scope="col">Grounding</th>
                    <th scope="col">Hallucinations</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((run) => (
                    <tr key={run.id}>
                      <td>{new Date(run.createdAt).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</td>
                      <td>{run.caseName}</td>
                      <td>{run.label}</td>
                      <td>{decisionLabel(run.decision)}</td>
                      <td>{formatScore(run.clauseF1)}</td>
                      <td>{formatDelta(run.clauseF1Delta)}</td>
                      <td>{formatScore(run.citationGrounding)}</td>
                      <td>{run.hallucinationCount}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}
