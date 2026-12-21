import type { Db } from "../db";
import { daysBetween, monthKey } from "../lib/dates";
import { getInvoice } from "./invoices";

export interface AgingBucket {
  label: "current" | "1-30" | "31-60" | "61-90" | "90+";
  count: number;
  balance_cents: number;
}

/**
 * Open balances as of a date, grouped by days past due. "current" is not yet due.
 * Includes sent and partially_paid invoices issued on or before `asOf`; payments
 * made after `asOf` are ignored, so the report can be run for past dates.
 */
export function agingReport(db: Db, asOf: string): AgingBucket[] {
  const buckets: AgingBucket[] = [
    { label: "current", count: 0, balance_cents: 0 },
    { label: "1-30", count: 0, balance_cents: 0 },
    { label: "31-60", count: 0, balance_cents: 0 },
    { label: "61-90", count: 0, balance_cents: 0 },
    { label: "90+", count: 0, balance_cents: 0 },
  ];
  const ids = db
    .prepare("SELECT id FROM invoices WHERE status IN ('sent', 'partially_paid', 'paid') AND issue_date <= ?")
    .all(asOf) as { id: number }[];
  for (const { id } of ids) {
    const inv = getInvoice(db, id);
    const paidByThen = inv.payments.filter((p) => p.paid_on <= asOf).reduce((a, p) => a + p.amount_cents, 0);
    const open = inv.totals.total_cents - paidByThen;
    if (open <= 0) continue;
    const late = daysBetween(inv.due_date, asOf);
    const b =
      late <= 0 ? buckets[0] : late <= 30 ? buckets[1] : late <= 60 ? buckets[2] : late <= 90 ? buckets[3] : buckets[4];
    b.count += 1;
    b.balance_cents += open;
  }
  return buckets;
}

/** Payments received per month (YYYY-MM) in a calendar year. Months with none are 0. */
export function revenueByMonth(db: Db, year: number): { month: string; received_cents: number }[] {
  const rows = db
    .prepare("SELECT paid_on, amount_cents FROM payments WHERE paid_on >= ? AND paid_on <= ?")
    .all(`${year}-01-01`, `${year}-12-31`) as { paid_on: string; amount_cents: number }[];
  const months = Array.from({ length: 12 }, (_, i) => `${year}-${String(i + 1).padStart(2, "0")}`);
  const totals = new Map(months.map((m) => [m, 0]));
  for (const r of rows) totals.set(monthKey(r.paid_on), (totals.get(monthKey(r.paid_on)) ?? 0) + r.amount_cents);
  return months.map((m) => ({ month: m, received_cents: totals.get(m) ?? 0 }));
}
