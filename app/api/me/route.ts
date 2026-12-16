import { getIdentity } from "../../../cursor/identity.js";

import { getMe } from "../../../webapp/lib/handlers";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export function GET(request: Request) {
  return getMe(request, getIdentity);
}
