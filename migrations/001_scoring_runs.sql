create table if not exists scoring_runs (
  id text primary key,
  owner text not null,
  stage text not null,
  case_name text not null,
  label text not null,
  alias_mode text not null,
  decision text not null,
  note text not null,
  clause_f1 double precision not null,
  risk_precision double precision not null,
  risk_recall double precision not null,
  risk_severity_accuracy double precision not null,
  citation_grounding double precision not null,
  citation_grounded integer not null,
  citation_total integer not null,
  hallucination_count integer not null,
  blocker_count integer not null,
  review_item_count integer not null,
  result_json text not null,
  created_at timestamptz not null default now()
);

create index if not exists scoring_runs_owner_stage_created_idx
  on scoring_runs (owner, stage, created_at);
