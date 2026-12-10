export function basename(path: string | null | undefined): string {
  if (!path) return "";
  const parts = path.replace(/\\/g, "/").split("/");
  return parts[parts.length - 1] || path;
}

export function dirname(path: string | null | undefined): string {
  if (!path) return "";
  const normalized = path.replace(/\\/g, "/");
  const index = normalized.lastIndexOf("/");
  return index > 0 ? normalized.slice(0, index) : ".";
}

export function joinPath(dir: string | null | undefined, name: string | null | undefined): string {
  if (!name) return "";
  if (name.startsWith("/")) return name;
  const base = String(dir || "").replace(/\/+$/, "");
  return base ? `${base}/${name}` : name;
}

export function formatNumber(value: unknown, digits = 2): string {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(digits) : "—";
}

export function formatPct(value: unknown, digits = 2): string {
  const number = Number(value);
  return Number.isFinite(number) ? `${(number * 100).toFixed(digits)}%` : "—";
}

export function formatSeconds(value: unknown): string {
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(1)}s` : "—";
}

export type Tone = "neutral" | "ok" | "warn" | "bad" | "info" | "purple";

/** Job states that end background polling and unlock the review link. */
export const TERMINAL_JOB_STATES = [
  "done",
  "verify-failed",
  "needs-review",
  "cancelled",
  "error",
] as const;

export function isTerminalJobState(state: string | null | undefined): boolean {
  return TERMINAL_JOB_STATES.includes(
    String(state || "") as (typeof TERMINAL_JOB_STATES)[number],
  );
}

export function statusTone(status: string | null | undefined): Tone {
  const value = String(status || "");
  if (
    value.includes("verify-failed") ||
    value.includes("verification-failed") ||
    value.includes("not-located") ||
    value.includes("anchor-missing") ||
    value.includes("outside-page") ||
    value.includes("overlay-missing") ||
    value.includes("degenerate-box") ||
    value.includes("page-not-present") ||
    value.includes("page-type-mismatch") ||
    value === "registration-failed" ||
    value === "masking-failed" ||
    value === "missing-output-page" ||
    value === "out-of-range" ||
    value === "error" ||
    value === "failed"
  ) {
    return "bad";
  }
  if (
    value.includes("replaced") ||
    value.startsWith("erased") ||
    value === "overlay" ||
    value === "done" ||
    value === "masked" ||
    value === "ok"
  ) {
    return "ok";
  }
  if (
    value === "unrecognized" ||
    value === "no-fields" ||
    value === "not-masked" ||
    value === "no-located-fields" ||
    value === "needs-review" ||
    value === "warn" ||
    value === "queued" ||
    value === "cancelled"
  ) {
    return "warn";
  }
  if (value === "running") return "info";
  return "neutral";
}

export function kindColor(kind: string | null | undefined): string {
  switch (kind) {
    case "blank":
      return "#6b7280";
    case "region":
      return "#7c3aed";
    case "overlay_image":
      return "#0e7490";
    default:
      return "#2563eb";
  }
}
