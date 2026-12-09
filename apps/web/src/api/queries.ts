import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import type { Job, ManifestRecord, PiiQueueRow } from "@/api/types";

export function usePdfs(dir?: string, config?: string) {
  return useQuery({
    queryKey: ["pdfs", dir ?? "", config ?? ""],
    queryFn: () => api.pdfs(dir, config),
  });
}

export function usePdfInfo(pdf?: string) {
  return useQuery({
    queryKey: ["pdfinfo", pdf ?? ""],
    queryFn: () => api.pdfInfo(pdf as string),
    enabled: Boolean(pdf),
  });
}

export function useManifest(out?: string) {
  return useQuery({
    queryKey: ["manifest", out ?? ""],
    queryFn: () => api.manifest(out as string),
    enabled: Boolean(out),
  });
}

export function usePiiQueue(out?: string) {
  return useQuery<PiiQueueRow[]>({
    queryKey: ["pii-queue", out ?? ""],
    queryFn: () => api.piiQueue(out as string),
    enabled: Boolean(out),
  });
}

export function useJob(jobId?: string | null) {
  return useQuery<Job>({
    queryKey: ["job", jobId ?? ""],
    queryFn: () => api.job(jobId as string),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const data = query.state.data;
      return data && (data.state === "running" || data.state === "queued") ? 700 : false;
    },
  });
}

export type ManifestPayload = ManifestRecord[] | { docs: ManifestRecord[] };
