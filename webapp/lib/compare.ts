export type RunSummary = {
  id: string;
  caseName: string;
  label: string;
  decision: string;
  clauseF1: number;
  citationGrounding: number;
  hallucinationCount: number;
  createdAt: string;
};

export type ComparedRun = RunSummary & { clauseF1Delta: number | null };

export function withDeltas(runs: RunSummary[]): ComparedRun[] {
  const chronological = [...runs].sort(
    (a, b) => a.createdAt.localeCompare(b.createdAt) || a.id.localeCompare(b.id),
  );
  const previous = new Map<string, number>();
  const deltas = new Map<string, number | null>();
  for (const run of chronological) {
    const prior = previous.get(run.caseName);
    deltas.set(run.id, prior === undefined ? null : run.clauseF1 - prior);
    previous.set(run.caseName, run.clauseF1);
  }
  return runs.map((run) => ({ ...run, clauseF1Delta: deltas.get(run.id) ?? null }));
}

export function series(runs: RunSummary[], caseName: string): RunSummary[] {
  return runs
    .filter((run) => run.caseName === caseName)
    .sort((a, b) => a.createdAt.localeCompare(b.createdAt) || a.id.localeCompare(b.id));
}

export function formatScore(value: number): string {
  return value.toFixed(2);
}

export function formatDelta(value: number | null): string {
  if (value === null) return "—";
  const text = value.toFixed(2);
  return value > 0 ? `+${text}` : text;
}
