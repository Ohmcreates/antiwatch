/**
 * Shared formatting utilities for Indian currency, percentages, and dates.
 * Never silently substitutes 0 for missing/null values.
 */

export function formatINR(
  value: number | null | undefined,
  fallback = "Not available"
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return fallback;
  }
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value);
}

export function formatPercent(
  value: number | null | undefined,
  fallback = "Not reported"
): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return fallback;
  }
  return `${value.toFixed(1)}%`;
}

export function formatDate(
  iso: string | null | undefined,
  fallback = "Not available"
): string {
  if (!iso) return fallback;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return fallback;
  return parsed.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}
