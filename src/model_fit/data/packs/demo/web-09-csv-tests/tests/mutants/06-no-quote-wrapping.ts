// mutant: breaks behavior 3: a field whose only special character is a double quote is not wrapped in double quotes (its quotes are still doubled)
// Minimal RFC 4180 CSV writer. Fields with a comma, quote, or line break are quoted,
// and quotes inside them are doubled.

export function csvField(value: unknown): string {
  if (value === null || value === undefined) return "";
  const s = String(value);
  const escaped = s.replace(/"/g, '""');
  if (/[,\r\n]/.test(s)) return `"${escaped}"`;
  return escaped;
}

export function csvRow(values: unknown[]): string {
  return values.map(csvField).join(",");
}

export function toCsv(header: string[], rows: unknown[][]): string {
  return [csvRow(header), ...rows.map(csvRow)].join("\r\n") + "\r\n";
}
