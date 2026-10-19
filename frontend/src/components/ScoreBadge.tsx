/** The overall match score. The band is spelled out in words so colour is never the only signal. */
export function scoreBand(score: number): { key: "high" | "mid" | "low"; label: string } {
  if (score >= 75) return { key: "high", label: "High match" };
  if (score >= 50) return { key: "mid", label: "Medium match" };
  return { key: "low", label: "Low match" };
}

export function ScoreBadge({ score, size = "normal" }: { score: number; size?: "normal" | "large" }) {
  const band = scoreBand(score);
  return (
    <div
      className={`score score--${band.key} score--${size}`}
      role="img"
      aria-label={`Match score ${score} out of 100, ${band.label.toLowerCase()}`}
    >
      <span className="score__value" aria-hidden="true">
        {score}
      </span>
      <span className="score__label" aria-hidden="true">
        {band.label}
      </span>
    </div>
  );
}
