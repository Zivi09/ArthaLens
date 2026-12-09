/**
 * Formatting helpers for INR currency, Indian numbering, percentages, and dates.
 */

export function formatINR(amount: number, decimals = 0): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(amount);
}

export function formatCrores(cr: number | null | undefined): string {
  if (cr === null || cr === undefined || Number.isNaN(cr)) {
    return "—";
  }
  return `₹${new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: 0,
  }).format(cr)} Cr`;
}

export function formatSignedPct(val: number, decimals = 2): string {
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(decimals)}%`;
}

export function formatPct(val: number, decimals = 1): string {
  return `${val.toFixed(decimals)}%`;
}

export function formatProbPct(prob: number): string {
  const pct = prob <= 1 ? prob * 100 : prob;
  return `${Math.round(pct)}%`;
}

export function formatTimestamp(isoString: string): string {
  try {
    const dt = new Date(isoString);
    if (Number.isNaN(dt.getTime())) return isoString;
    return dt.toLocaleString("en-IN", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }) + " IST";
  } catch {
    return isoString;
  }
}
