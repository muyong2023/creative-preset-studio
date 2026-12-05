import type { Job } from "../types";

interface Props {
  jobs: Job[];
  currentId: string | null;
  onOpen: (job: Job) => void;
  onRerun: (job: Job) => void;
}

export function HistoryPanel({ jobs, currentId, onOpen, onRerun }: Props) {
  if (jobs.length === 0) return null;
  return (
    <section className="history">
      <h3>Recent runs</h3>
      <ul>
        {jobs.map((job) => {
          const thumb = job.variations.find((v) => v.images[0])?.images[0];
          return (
            <li key={job.id} className={job.id === currentId ? "current" : ""}>
              <button type="button" className="open" onClick={() => onOpen(job)}>
                {thumb ? <img src={thumb} alt="" /> : <span className="thumb-placeholder" />}
                <span>
                  <strong>{job.preset_name}</strong>
                  <small>
                    {new Date(job.created_at * 1000).toLocaleTimeString()} · {job.variations.length} variation
                    {job.variations.length > 1 ? "s" : ""} · {job.status}
                  </small>
                </span>
              </button>
              <button type="button" className="rerun" onClick={() => onRerun(job)} title="Load these settings into the form">
                Reuse settings
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
