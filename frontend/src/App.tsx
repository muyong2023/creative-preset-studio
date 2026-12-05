import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "./api";
import { HistoryPanel } from "./components/HistoryPanel";
import { defaultValues, ParamForm } from "./components/ParamForm";
import { PresetPicker } from "./components/PresetPicker";
import { ResultsGrid } from "./components/ResultsGrid";
import type { Job, ParamValues, Preset } from "./types";

const POLL_MS = 1500;
const isActive = (job: Job | null) => job !== null && (job.status === "queued" || job.status === "running");

export default function App() {
  const [presets, setPresets] = useState<Preset[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [preset, setPreset] = useState<Preset | null>(null);
  const [values, setValues] = useState<ParamValues>({});
  const [variations, setVariations] = useState(2);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [history, setHistory] = useState<Job[]>([]);

  const selectPreset = useCallback((p: Preset, initial?: ParamValues) => {
    setPreset(p);
    setValues({ ...defaultValues(p), ...initial });
    setError(null);
  }, []);

  useEffect(() => {
    Promise.all([api.presets(), api.jobs()])
      .then(([ps, js]) => {
        setPresets(ps);
        setHistory(js);
        if (ps[0]) selectPreset(ps[0]);
      })
      .catch((e) => setLoadError(e instanceof Error ? e.message : "Could not reach the studio service"));
  }, [selectPreset]);

  // Poll the active job until every variation is finished.
  useEffect(() => {
    if (!job || !isActive(job)) return;
    const timer = setTimeout(async () => {
      try {
        const fresh = await api.job(job.id);
        setJob(fresh);
        setHistory((h) => h.map((j) => (j.id === fresh.id ? fresh : j)));
      } catch {
        setJob({ ...job }); // transient error: schedule another poll
      }
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [job]);

  async function submit() {
    if (!preset) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await api.createJob(preset.id, values, variations);
      setJob(created);
      setHistory((h) => [created, ...h]);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError("Something went wrong"));
    } finally {
      setSubmitting(false);
    }
  }

  function rerun(j: Job) {
    const p = presets.find((x) => x.id === j.preset_id);
    if (p) selectPreset(p, j.params as ParamValues);
  }

  async function open(j: Job) {
    setJob(j);
    if (isActive(j)) return; // polling effect will refresh it
    try {
      setJob(await api.job(j.id));
    } catch {
      /* keep the cached copy */
    }
  }

  if (loadError) {
    return (
      <main className="fatal">
        <h1>Creative Preset Studio</h1>
        <p>{loadError}</p>
      </main>
    );
  }

  return (
    <div className="app">
      <aside>
        <h1>Creative Preset Studio</h1>
        <p className="tagline">Guided AI workflows for creative teams</p>
        <PresetPicker presets={presets} selectedId={preset?.id ?? null} onSelect={(p) => selectPreset(p)} />
      </aside>
      <section className="workspace">
        {preset && (
          <ParamForm
            preset={preset}
            values={values}
            onChange={setValues}
            variations={variations}
            onVariationsChange={setVariations}
            onSubmit={submit}
            submitting={submitting}
            error={error}
          />
        )}
        <div className="output">
          <ResultsGrid job={job} onReuseSeed={(seed) => setValues((v) => ({ ...v, seed }))} />
          <HistoryPanel jobs={history} currentId={job?.id ?? null} onOpen={open} onRerun={rerun} />
        </div>
      </section>
    </div>
  );
}
