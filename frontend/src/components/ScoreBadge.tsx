interface ScoreBadgeProps {
  score: number;
}

export function ScoreBadge({ score }: ScoreBadgeProps) {
  let tone = "bg-[#f1f0ea] text-[#475569] border-[#e4e2da]";
  let label = "Minimal";
  if (score >= 70) {
    tone = "bg-[#D65A5A]/12 text-[#9b2c2c] border-[#D65A5A]/35";
    label = "High";
  } else if (score >= 40) {
    tone = "bg-[#E6A84A]/15 text-[#92580a] border-[#E6A84A]/40";
    label = "Medium";
  } else if (score >= 15) {
    tone = "bg-[#40A982]/12 text-[#1f6f52] border-[#40A982]/35";
    label = "Low";
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold font-mono-tabular ${tone}`}
    >
      <span>{score.toFixed(1)}</span>
      <span className="font-sans font-medium opacity-80">{label}</span>
    </span>
  );
}
