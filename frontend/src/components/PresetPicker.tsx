import type { Preset } from "../types";

interface Props {
  presets: Preset[];
  selectedId: string | null;
  onSelect: (preset: Preset) => void;
}

export function PresetPicker({ presets, selectedId, onSelect }: Props) {
  const byCategory = presets.reduce<Record<string, Preset[]>>((acc, p) => {
    (acc[p.category] ??= []).push(p);
    return acc;
  }, {});

  return (
    <nav className="presets" aria-label="Presets">
      {Object.entries(byCategory).map(([category, items]) => (
        <section key={category}>
          <h3>{category}</h3>
          {items.map((p) => (
            <button
              key={p.id}
              className={`preset-card${p.id === selectedId ? " selected" : ""}`}
              onClick={() => onSelect(p)}
              aria-pressed={p.id === selectedId}
            >
              <strong>{p.name}</strong>
              <span>{p.description}</span>
            </button>
          ))}
        </section>
      ))}
    </nav>
  );
}
