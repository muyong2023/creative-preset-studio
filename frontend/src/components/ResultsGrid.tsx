import type { Job } from "../types";

interface Props {
  job: Job | null;
  onReuseSeed: (seed: number) => void;
}

const STATUS_LABEL = { queued: "Waiting for a GPU…", running: "Generating…", done: "Done", error: "Failed" };

export function ResultsGrid({ job, onReuseSeed }: Props) {
  if (!job) {
    return (
      <div className="results empty">
        <p>Pick a preset, describe what you need, and hit Generate. Results show up here.</p>
      </div>
    );
  }

  return (
    <div className="results">
      <header>
        <h2>{job.preset_name}</h2>
        <span className={`badge ${job.status}`}>{STATUS_LABEL[job.status]}</span>
      </header>
      <div className="grid">
        {job.variations.map((v, i) => (
          <figure key={i} className={`tile ${v.status}`}>
            {v.images[0] ? (
              <a href={v.images[0]} target="_blank" rel="noreferrer">
                <img src={v.images[0]} alt={`Variation ${i + 1}, seed ${v.seed}`} />
              </a>
            ) : (
              <div className="placeholder">{v.status === "error" ? v.error ?? "Failed" : STATUS_LABEL[v.status]}</div>
            )}
            <figcaption>
              <span>Seed {v.seed}</span>
              <span className="actions">
                <button type="button" onClick={() => onReuseSeed(v.seed)} title="Put this seed in the form to refine it">
                  Use seed
                </button>
                {v.images[0] && (
                  <a href={v.images[0]} download={`${job.preset_id}-${v.seed}.png`}>
                    Download
                  </a>
                )}
              </span>
            </figcaption>
          </figure>
        ))}
      </div>
    </div>
  );
}
