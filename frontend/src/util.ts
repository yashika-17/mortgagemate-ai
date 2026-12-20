import type { DocType } from "./types";

export const DOC_LABELS: Record<DocType, string> = {
  pay_stub: "Pay stub", bank_statement: "Bank statement", w2: "W-2", photo_id: "Photo ID",
};
export const REQUIRED: DocType[] = ["pay_stub", "bank_statement", "w2", "photo_id"];
export const docLabel = (type: string) => DOC_LABELS[type as DocType] ?? type.replace(/_/g, " ");

export const money = (value: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);

export const percent = (ratio: number | null) => (ratio === null ? "n/a" : `${(ratio * 100).toFixed(1)}%`);

export function when(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

export function ago(iso: string, now = Date.now()): string {
  const seconds = Math.round((now - new Date(iso).getTime()) / 1000);
  if (Number.isNaN(seconds)) return "";
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return `${Math.floor(seconds / 86400)} d ago`;
}

export function bytes(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(0)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

export const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("") || "?";

export const STATUS_TONE: Record<string, "green" | "amber" | "red" | "blue" | "gray" | "indigo"> = {
  OK: "green", NEEDS_REVIEW: "amber", UNREADABLE: "red",
  pending: "amber", approved: "green", rejected: "gray", superseded: "gray",
  queued: "blue", sending: "blue", sent: "green", preview: "indigo", failed: "red", uncertain: "amber",
  ok: "green", needs_review: "amber", not_run: "gray",
};
