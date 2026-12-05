import type { Job, ParamValues, Preset } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public field: string | null = null,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let field: string | null = null;
    try {
      const body = await res.json();
      const detail = body?.detail;
      if (detail && typeof detail === "object" && "message" in detail) {
        message = detail.message;
        field = detail.field ?? null;
      } else if (Array.isArray(detail) && detail[0]?.msg) {
        message = detail[0].msg;
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(message, field);
  }
  return res.json() as Promise<T>;
}

export const api = {
  presets: () => request<Preset[]>("/api/presets"),
  jobs: () => request<Job[]>("/api/jobs"),
  job: (id: string) => request<Job>(`/api/jobs/${id}`),
  createJob: (presetId: string, params: ParamValues, variations: number) =>
    request<Job>("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset_id: presetId, params, variations }),
    }),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ name: string }>("/api/uploads", { method: "POST", body: form });
  },
};
