// Build-time data access: reads the JSON snapshot written by `tcm export`.
import fs from "node:fs";
import path from "node:path";
import type { Legislator, LegislatorDetail, Meta, SnapshotRow } from "./types";

const DATA_DIR = path.join(process.cwd(), "public", "data");

function read<T>(rel: string): T | null {
  const p = path.join(DATA_DIR, rel);
  if (!fs.existsSync(p)) return null;
  return JSON.parse(fs.readFileSync(p, "utf-8")) as T;
}

export const getMeta = () => read<Meta>("meta.json");
export const getLegislators = () => read<Legislator[]>("legislators.json") ?? [];
export const getSnapshot = (session: string) => read<SnapshotRow[]>(`snapshot/${session}.json`) ?? [];
export const getLegislatorDetail = (id: string) => read<LegislatorDetail>(`legislators/${id}.json`);

export function getAllSnapshots(meta: Meta | null): Record<string, SnapshotRow[]> {
  const out: Record<string, SnapshotRow[]> = {};
  for (const s of meta?.sessions ?? []) out[s] = getSnapshot(s);
  return out;
}
