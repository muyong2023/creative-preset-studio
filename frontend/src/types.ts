export type ParamType = "text" | "textarea" | "select" | "slider" | "image" | "seed";

export interface Option {
  value: string;
  label: string;
  help?: string;
}

export interface Param {
  id: string;
  label: string;
  type: ParamType;
  help?: string;
  required?: boolean;
  default?: string | number | null;
  options?: Option[];
  min?: number;
  max?: number;
  step?: number;
}

export interface Preset {
  id: string;
  name: string;
  description: string;
  category: string;
  params: Param[];
}

export type JobStatus = "queued" | "running" | "done" | "error";

export interface Variation {
  seed: number;
  status: JobStatus;
  error: string | null;
  images: string[];
}

export interface Job {
  id: string;
  preset_id: string;
  preset_name: string;
  params: Record<string, unknown>;
  created_at: number;
  status: JobStatus;
  variations: Variation[];
}

export type ParamValues = Record<string, string | number | null>;
