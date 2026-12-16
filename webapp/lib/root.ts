import { existsSync } from "node:fs";
import path from "node:path";

export function repoRoot(): string {
  let dir = process.cwd();
  for (let i = 0; i < 8; i += 1) {
    if (existsSync(path.join(dir, "pyproject.toml")) && existsSync(path.join(dir, "webapp", "bridge.py"))) {
      return dir;
    }
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return process.cwd();
}
