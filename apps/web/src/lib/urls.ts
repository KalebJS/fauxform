export function pageUrl(pdf: string, page: number, dpi = 150): string {
  return `/api/page?pdf=${encodeURIComponent(pdf)}&page=${page}&dpi=${dpi}`;
}

export function cropUrl(
  pdf: string,
  page: number,
  box: number[] | null | undefined,
  dpi = 200,
  pad = 4,
): string | null {
  if (!pdf || !Array.isArray(box) || box.length !== 4) return null;
  return `/api/crop?pdf=${encodeURIComponent(pdf)}&page=${page}&box=${encodeURIComponent(box.join(","))}&dpi=${dpi}&pad=${pad}`;
}
