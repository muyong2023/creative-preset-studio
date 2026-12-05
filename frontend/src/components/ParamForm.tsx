import { useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "../api";
import type { Param, ParamValues, Preset } from "../types";

interface Props {
  preset: Preset;
  values: ParamValues;
  onChange: (values: ParamValues) => void;
  variations: number;
  onVariationsChange: (n: number) => void;
  onSubmit: () => void;
  submitting: boolean;
  error: ApiError | null;
}

export function defaultValues(preset: Preset): ParamValues {
  return Object.fromEntries(preset.params.map((p) => [p.id, p.default ?? (p.type === "seed" ? null : "")]));
}

export function ParamForm(props: Props) {
  const { preset, values, onChange, variations, onVariationsChange, onSubmit, submitting, error } = props;
  const set = (id: string, v: string | number | null) => onChange({ ...values, [id]: v });

  return (
    <form
      className="param-form"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <header>
        <h2>{preset.name}</h2>
        <p>{preset.description}</p>
      </header>

      {preset.params.map((p) => (
        <Field key={p.id} param={p} error={error?.field === p.id ? error.message : null}>
          <Control param={p} value={values[p.id] ?? null} onChange={(v) => set(p.id, v)} />
        </Field>
      ))}

      <Field
        param={{ id: "variations", label: "Variations", type: "select", help: "Each variation uses the next seed." }}
        error={error?.field === "variations" ? error.message : null}
      >
        <div className="segmented">
          {[1, 2, 3, 4].map((n) => (
            <button type="button" key={n} className={n === variations ? "on" : ""} onClick={() => onVariationsChange(n)}>
              {n}
            </button>
          ))}
        </div>
      </Field>

      {error && !error.field && <p className="form-error">{error.message}</p>}
      {error?.field && !preset.params.some((p) => p.id === error.field) && error.field !== "variations" && (
        <p className="form-error">{error.message}</p>
      )}

      <button className="primary" type="submit" disabled={submitting}>
        {submitting ? "Sending…" : "Generate"}
      </button>
    </form>
  );
}

function Field({ param, error, children }: { param: Param; error: string | null; children: ReactNode }) {
  return (
    <div className={`field${error ? " has-error" : ""}`}>
      <label htmlFor={`f-${param.id}`}>
        {param.label}
        {param.required && <span className="req"> *</span>}
      </label>
      {children}
      {error ? <p className="error">{error}</p> : param.help && <p className="help">{param.help}</p>}
    </div>
  );
}

function Control({
  param,
  value,
  onChange,
}: {
  param: Param;
  value: string | number | null;
  onChange: (v: string | number | null) => void;
}) {
  const id = `f-${param.id}`;
  switch (param.type) {
    case "text":
      return <input id={id} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />;
    case "textarea":
      return <textarea id={id} rows={3} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />;
    case "select":
      return (
        <div className="chips" id={id} role="radiogroup">
          {param.options?.map((o) => (
            <button
              type="button"
              role="radio"
              aria-checked={o.value === value}
              key={o.value}
              className={o.value === value ? "on" : ""}
              title={o.help}
              onClick={() => onChange(o.value)}
            >
              {o.label}
            </button>
          ))}
        </div>
      );
    case "slider":
      return (
        <div className="slider">
          <input
            id={id}
            type="range"
            min={param.min}
            max={param.max}
            step={param.step ?? 0.1}
            value={Number(value ?? param.default ?? param.min ?? 0)}
            onChange={(e) => onChange(Number(e.target.value))}
          />
          <output>{Number(value ?? param.default ?? 0)}</output>
        </div>
      );
    case "seed":
      return (
        <div className="seed">
          <input
            id={id}
            type="number"
            min={0}
            placeholder="Random"
            value={value === null || value === "" ? "" : String(value)}
            onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
          />
          <button type="button" onClick={() => onChange(null)} disabled={value === null || value === ""}>
            Randomize
          </button>
        </div>
      );
    case "image":
      return <ImageUpload id={id} value={value as string | null} onChange={onChange} />;
  }
}

function ImageUpload({ id, value, onChange }: { id: string; value: string | null; onChange: (v: string | null) => void }) {
  const [preview, setPreview] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);
  useEffect(() => {
    if (!value) setPreview(null); // form was reset
  }, [value]);

  async function handle(file: File | undefined) {
    if (!file) return;
    setPreview(URL.createObjectURL(file));
    setStatus("Uploading…");
    onChange(null);
    try {
      const { name } = await api.upload(file);
      onChange(name);
      setStatus(null);
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "Upload failed");
      setPreview(null);
    }
  }

  return (
    <div className="upload">
      <input id={id} type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => handle(e.target.files?.[0])} />
      {preview && <img src={preview} alt="Reference preview" />}
      {status && <p className="help">{status}</p>}
      {!preview && value && <p className="help">Using previously uploaded image.</p>}
    </div>
  );
}
