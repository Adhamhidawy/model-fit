// mutant: breaks behavior 4: double quotes inside a field are not doubled (the field is still wrapped)
// Minimal RFC 4180 CSV writer. Fields with a comma, quote, or line break are quoted,
// and quotes inside them are doubled.

export function csvField(value: unknown): string {
  if (value === null || value === undefined) return "";
  const s = String(value);
  if (/[",\r\n]/.test(s)) return `"${s}"`;
  return s;
}

export function csvRow(values: unknown[]): string {
  return values.map(csvField).join(",");
}

export function toCsv(header: string[], rows: unknown[][]): string {
  return [csvRow(header), ...rows.map(csvRow)].join("\r\n") + "\r\n";
}
