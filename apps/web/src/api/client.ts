import type {
  ConfigRaw,
  ConfigResponse,
  CreateProjectRequest,
  CreateProjectResponse,
  Job,
  ManifestRecord,
  PdfInfo,
  PdfItem,
  PiiAcceptResponse,
  PiiQueueRow,
  PiiRequest,
  RunRequest,
  RunResponse,
  StageResult,
  PiiData,
} from "@/api/types";

export class ApiError extends Error {
  status: number;
  body: unknown;

  constructor(message: string, status: number, body: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

const JSON_HEADERS = { "content-type": "application/json" };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const message =
      body && typeof body === "object" && "error" in body
        ? String((body as { error: unknown }).error)
        : `Request failed (${response.status})`;
    throw new ApiError(message, response.status, body);
  }
  return body as T;
}

export const api = {
  config(path?: string | null): Promise<ConfigResponse> {
    const query = path ? `?path=${encodeURIComponent(path)}` : "";
    return request<ConfigResponse>(`/api/config${query}`);
  },

  saveConfig(path: string, config: ConfigRaw): Promise<{ ok: boolean; path: string }> {
    return request<{ ok: boolean; path: string }>(
      `/api/config?path=${encodeURIComponent(path)}`,
      {
        method: "POST",
        headers: JSON_HEADERS,
        body: JSON.stringify(config),
      },
    );
  },

  createProject(body: CreateProjectRequest): Promise<CreateProjectResponse> {
    return request<CreateProjectResponse>("/api/projects", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    });
  },

  pdfs(dir?: string, config?: string): Promise<PdfItem[]> {
    const params = new URLSearchParams();
    if (dir) params.set("dir", dir);
    if (config) params.set("config", config);
    const query = params.toString();
    return request<PdfItem[]>(`/api/pdfs${query ? `?${query}` : ""}`);
  },

  pdfInfo(pdf: string): Promise<PdfInfo> {
    return request<PdfInfo>(`/api/pdfinfo?pdf=${encodeURIComponent(pdf)}`);
  },

  manifest(out: string): Promise<ManifestRecord[] | { docs: ManifestRecord[] }> {
    return request<ManifestRecord[] | { docs: ManifestRecord[] }>(
      `/api/manifest?out=${encodeURIComponent(out)}`,
    );
  },

  run(body: RunRequest): Promise<RunResponse> {
    return request<RunResponse>("/api/run", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    });
  },

  job(jobId: string): Promise<Job> {
    return request<Job>(`/api/run/${encodeURIComponent(jobId)}`);
  },

  cancel(jobId: string): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>(`/api/job/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    });
  },

  pii(body: PiiRequest): Promise<StageResult<PiiData>> {
    return request<StageResult<PiiData>>("/api/pii", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    });
  },

  acceptPii(body: {
    config?: string;
    candidates: unknown[];
  }): Promise<PiiAcceptResponse> {
    return request<PiiAcceptResponse>("/api/pii/accept", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    });
  },

  piiQueue(out: string): Promise<PiiQueueRow[]> {
    return request<PiiQueueRow[]>(`/api/pii/queue?out=${encodeURIComponent(out)}`);
  },
};
