// mutant: breaks behavior 1: a plain string field (no comma, quote, CR, or LF) is wrapped in double quotes instead of written unchanged
// Minimal RFC 4180 CSV writer. Fields with a comma, quote, or line break are quoted,
// and quotes inside them are doubled.

export function csvField(value: unknown): string {
  if (value === null || value === undefined) return "";
  const s = String(value);
  if (/[",\r\n]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  if (typeof value === "string") return `"${s}"`;
  return s;
}

export function csvRow(values: unknown[]): string {
  return values.map(csvField).join(",");
}

export function toCsv(header: string[], rows: unknown[][]): string {
  return [csvRow(header), ...rows.map(csvRow)].join("\r\n") + "\r\n";
}
