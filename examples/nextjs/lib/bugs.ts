/**
 * The bug switches. Same idea as the Python app: BUG_MODES=trim_newest,shared_memory
 * turns bugs on, and with no bugs on the app is the fixed version.
 */

export const ALL_BUGS = [
  "trim_newest",
  "split_tool_pair",
  "shared_memory",
  "stale_facts_cache",
  "tool_output_bloat",
  "unbound_session",
] as const;

export type Bug = (typeof ALL_BUGS)[number];

export function activeBugs(raw: string | undefined = process.env.BUG_MODES): Set<Bug> {
  const names = (raw ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  for (const name of names) {
    if (!(ALL_BUGS as readonly string[]).includes(name)) {
      throw new Error(`Unknown bug mode "${name}". Known: ${ALL_BUGS.join(", ")}`);
    }
  }
  return new Set(names as Bug[]);
}
