import { readFile } from "node:fs/promises";
import path from "node:path";

import { repoRoot } from "./root";

export const CASES = ["nda", "saas", "dpa"] as const;
export type CaseName = (typeof CASES)[number];

const FILES: Record<CaseName, string> = {
  nda: "nda_stub.json",
  saas: "saas_stub.json",
  dpa: "dpa_stub.json",
};

export function isCaseName(value: string): value is CaseName {
  return (CASES as readonly string[]).includes(value);
}

export async function readSample(caseName: string): Promise<string> {
  if (!isCaseName(caseName)) throw new Error("unknown case");
  return readFile(path.join(repoRoot(), "fixtures", FILES[caseName]), "utf8");
}
