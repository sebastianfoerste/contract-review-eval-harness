import { getSample } from "../../../webapp/lib/handlers";

export const runtime = "nodejs";

export function GET(request: Request) {
  const caseName = new URL(request.url).searchParams.get("case") ?? "";
  return getSample(caseName);
}
