// mutant: breaks behavior 2: undefined is written as the text "undefined" instead of an empty field
// Minimal RFC 4180 CSV writer. Fields with a comma, quote, or line break are quoted,
// and quotes inside them are doubled.

export function csvField(value: unknown): string {
  if (value === null) return "";
  const s = String(value);
  if (/[",\r\n]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

export function csvRow(values: unknown[]): string {
  return values.map(csvField).join(",");
}

export function toCsv(header: string[], rows: unknown[][]): string {
  return [csvRow(header), ...rows.map(csvRow)].join("\r\n") + "\r\n";
}
