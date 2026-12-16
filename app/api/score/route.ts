import { getIdentity } from "../../../cursor/identity.js";

import { postScore } from "../../../webapp/lib/handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 60;

export function POST(request: Request) {
  return postScore(request, { getIdentity });
}
