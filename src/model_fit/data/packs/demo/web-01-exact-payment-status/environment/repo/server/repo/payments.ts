import type { Db } from "../db";
import { badRequest, conflict } from "../lib/errors";
import { getInvoice, logStatus, type Invoice, type InvoiceStatus } from "./invoices";

/**
 * Record a payment. A payment may not exceed the open balance. The invoice becomes
 * partially_paid while a balance remains and paid when the balance reaches zero.
 */
export function recordPayment(
  db: Db,
  invoiceId: number,
  p: { amount_cents: number; paid_on: string; method: string; reference?: string },
): Invoice {
  const inv = getInvoice(db, invoiceId);
  if (inv.status === "draft") throw conflict("send the invoice before recording payments");
  if (inv.status === "void") throw conflict("cannot pay a void invoice");
  if (inv.status === "paid") throw conflict("invoice is already paid");
  if (p.paid_on < inv.issue_date) throw badRequest("payment date is before the issue date");
  if (p.amount_cents > inv.balance_cents) {
    throw badRequest(`payment exceeds the open balance of ${inv.balance_cents} cents`);
  }
  db.transaction(() => {
    db.prepare("INSERT INTO payments (invoice_id, amount_cents, paid_on, method, reference) VALUES (?, ?, ?, ?, ?)").run(
      invoiceId,
      p.amount_cents,
      p.paid_on,
      p.method,
      p.reference ?? null,
    );
    const balance = inv.totals.total_cents - inv.paid_cents;
    const next: InvoiceStatus = balance === 0 ? "paid" : "partially_paid";
    if (next !== inv.status) {
      db.prepare("UPDATE invoices SET status = ? WHERE id = ?").run(next, invoiceId);
      logStatus(db, invoiceId, inv.status, next);
    }
  })();
  return getInvoice(db, invoiceId);
}
