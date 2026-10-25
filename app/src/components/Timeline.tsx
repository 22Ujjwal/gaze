import { formatRange, formatTime } from "../lib";
import type { MethodId, MethodResult } from "../types";

interface Props {
  duration: number;
  results: Record<MethodId, MethodResult>;
  onSeek: (relativeSeconds: number) => void;
}

const LANES: { id: MethodId; label: string }[] = [
  { id: "whole", label: "Whole video" },
  { id: "tracer", label: "TRACER" },
];

const pct = (t: number, duration: number) => `${(t / duration) * 100}%`;

export function Timeline({ duration, results, onSeek }: Props) {
  const ticks: number[] = [];
  for (let t = 0; t < duration; t += 60) ticks.push(t);

  return (
    <div className="timeline" role="group" aria-label="Footage timeline, source-relative">
      <div className="lane lane-source">
        <span className="lane-label">Source</span>
        <button
          type="button"
          className="track source-track"
          aria-label={`Seek anywhere in the source, 0:00 to ${formatTime(duration)}`}
          onClick={(e) => {
            const box = e.currentTarget.getBoundingClientRect();
            onSeek(((e.clientX - box.left) / box.width) * duration);
          }}
        >
          {ticks.map((t) => (
            <span key={t} className="tick" style={{ left: pct(t, duration) }}>
              {formatTime(t)}
            </span>
          ))}
          <span className="tick tick-end" style={{ left: "100%" }}>
            {formatTime(duration)}
          </span>
        </button>
      </div>

      {LANES.map(({ id, label }) => {
        const r = results[id];
        return (
          <div key={id} className={`lane lane-${id}`}>
            <span className="lane-label">{label}</span>
            <div className="track">
              {r.status === "not_run" && <span className="lane-empty">Not run for this question</span>}
              {r.returned.map((b, i) => (
                <button
                  key={`r${i}`}
                  type="button"
                  className={`block block-${b.kind}`}
                  style={{
                    left: pct(b.interval.start, duration),
                    width: pct(b.interval.end - b.interval.start, duration),
                    animationDelay: `${i * 70}ms`,
                  }}
                  title={`${b.label}, ${formatRange(b.interval)}`}
                  aria-label={`Given to the model: ${b.label}, ${formatRange(b.interval)}`}
                  onClick={() => onSeek(b.interval.start)}
                />
              ))}
              {r.cited.map((c, i) => (
                <button
                  key={`c${i}`}
                  type="button"
                  className="block block-cited"
                  style={{ left: pct(c.start, duration), width: pct(c.end - c.start, duration) }}
                  title={`Cited in the answer, ${formatRange(c)}`}
                  aria-label={`Cited in the answer: ${formatRange(c)}`}
                  onClick={() => onSeek(c.start)}
                />
              ))}
            </div>
          </div>
        );
      })}

      <p className="legend">
        <span className="key key-given" /> Given to the model
        <span className="key key-cited" /> Cited in the answer
      </p>
    </div>
  );
}
