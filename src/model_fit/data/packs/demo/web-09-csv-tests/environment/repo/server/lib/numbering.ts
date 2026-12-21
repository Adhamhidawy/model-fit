import type { Db } from "../db";

/**
 * Next invoice number for the year of the issue date: INV-2026-0001, INV-2026-0002, ...
 * Numbering restarts at 0001 each calendar year. Numbers are only assigned when an
 * invoice is sent, so drafts never burn a number.
 */
export function nextInvoiceNumber(db: Db, issueDate: string): string {
  const year = issueDate.slice(0, 4);
  // Compare the sequence part as a number: as text, "10000" would sort before "9999".
  const row = db
    .prepare(
      `SELECT MAX(CAST(substr(number, 10) AS INTEGER)) AS last FROM invoices
       WHERE number LIKE ?`,
    )
    .get(`INV-${year}-%`) as { last: number | null };
  const last = row.last ?? 0;
  return `INV-${year}-${String(last + 1).padStart(4, "0")}`;
}
