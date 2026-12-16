const LAST_OUT = "fauxform.web.lastOut";
const RECENT_OUTS = "fauxform.web.recentOuts";

export function getLastOut(): string {
  return localStorage.getItem(LAST_OUT) || "./out";
}

export function setLastOut(out: string): void {
  if (!out) return;
  localStorage.setItem(LAST_OUT, out);
}

export function recentOuts(): string[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(RECENT_OUTS) || "[]");
    return Array.isArray(parsed) ? parsed.filter((value) => typeof value === "string") : [];
  } catch {
    return [];
  }
}

export function rememberOut(out: string): void {
  if (!out) return;
  setLastOut(out);
  const next = [out, ...recentOuts().filter((value) => value !== out)].slice(0, 8);
  localStorage.setItem(RECENT_OUTS, JSON.stringify(next));
}

export function isReviewed(key: string): boolean {
  return localStorage.getItem(key) === "1";
}

export function setReviewed(key: string, value: boolean): void {
  if (value) localStorage.setItem(key, "1");
  else localStorage.removeItem(key);
}
