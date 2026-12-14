/**
 * Reading what we know about a user. The other two bugs live here.
 */

import type { Bug } from "./bugs";
import { getFacts } from "./db";

const FACTS_CACHE_TTL_MS = 60_000;
const factsCache = new Map<string, { facts: Record<string, string>; at: number }>();

export function readFacts(userId: string, bugs: Set<Bug>): Record<string, string> {
  if (bugs.has("stale_facts_cache")) {
    // BUG stale_facts_cache: a cache in front of the facts table with no
    // invalidation. A user who updates their address is told the old one for a minute.
    const hit = factsCache.get(userId);
    if (hit && Date.now() - hit.at < FACTS_CACHE_TTL_MS) return hit.facts;
    const facts = getFacts(userId);
    factsCache.set(userId, { facts, at: Date.now() });
    return facts;
  }
  return getFacts(userId);
}

export type WorkingMemory = { facts: Record<string, string> };

// Module scope lives as long as the server process, across every request and every user.
const sharedMemory: WorkingMemory = { facts: {} };

export function newWorkingMemory(bugs: Set<Bug>): WorkingMemory {
  if (bugs.has("shared_memory")) {
    // BUG shared_memory: one object for every request. Facts merged in for one
    // user are still there when the next user's prompt is built.
    return sharedMemory;
  }
  return { facts: {} };
}
