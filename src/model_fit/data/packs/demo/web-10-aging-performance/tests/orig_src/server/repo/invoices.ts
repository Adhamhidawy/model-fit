import type { Db } from "../db";
import { dueDate } from "../lib/dates";
import { conflict, notFound } from "../lib/errors";
import { computeTotals, type Discount, type InvoiceTotals, type RateTable, type TaxCode } from "../lib/totals";
import { nextInvoiceNumber } from "../lib/numbering";
import { getCustomer } from "./customers";

export type InvoiceStatus = "draft" | "sent" | "partially_paid" | "paid" | "void";

export interface Line {
  id: number;
  position: number;
  description: string;
  quantity: number;
  unit_price_cents: number;
  tax_code: TaxCode;
}

export interface Payment {
  id: number;
  amount_cents: number;
  paid_on: string;
  method: string;
  reference: string | null;
}

export interface InvoiceRow {
  id: number;
  customer_id: number;
  number: string | null;
  status: InvoiceStatus;
  issue_date: string;
  due_date: string;
  discount_type: "none" | "percent" | "fixed";
  discount_value: number;
  notes: string | null;
  created_at: string;
}

export interface Invoice extends InvoiceRow {
  customer_name: string;
  lines: Line[];
  payments: Payment[];
  totals: InvoiceTotals;
  paid_cents: number;
  balance_cents: number;
}

export interface NewLine {
  description: string;
  quantity: number;
  unit_price_cents: number;
  tax_code: TaxCode;
}

export function ratesFor(db: Db, region: string): RateTable {
  const rows = db.prepare("SELECT tax_code, basis_points FROM tax_rates WHERE region = ?").all(region) as {
    tax_code: TaxCode;
    basis_points: number;
  }[];
  const table: RateTable = { standard: 0, reduced: 0, exempt: 0 };
  for (const r of rows) table[r.tax_code] = r.basis_points;
  return table;
}

export function toDiscount(row: Pick<InvoiceRow, "discount_type" | "discount_value">): Discount {
  if (row.discount_type === "percent") return { type: "percent", basis_points: row.discount_value };
  if (row.discount_type === "fixed") return { type: "fixed", amount_cents: row.discount_value };
  return { type: "none" };
}

function fromDiscount(d: Discount): [string, number] {
  if (d.type === "percent") return ["percent", d.basis_points];
  if (d.type === "fixed") return ["fixed", d.amount_cents];
  return ["none", 0];
}

export function getInvoice(db: Db, id: number): Invoice {
  const row = db.prepare("SELECT * FROM invoices WHERE id = ?").get(id) as InvoiceRow | undefined;
  if (!row) throw notFound("invoice");
  const customer = getCustomer(db, row.customer_id);
  const lines = db
    .prepare("SELECT id, position, description, quantity, unit_price_cents, tax_code FROM line_items WHERE invoice_id = ? ORDER BY position")
    .all(id) as Line[];
  const payments = db
    .prepare("SELECT id, amount_cents, paid_on, method, reference FROM payments WHERE invoice_id = ? ORDER BY paid_on, id")
    .all(id) as Payment[];
  const totals = computeTotals(lines, toDiscount(row), ratesFor(db, customer.region), customer.tax_exempt);
  const paid = payments.reduce((acc, p) => acc + p.amount_cents, 0);
  return {
    ...row,
    customer_name: customer.name,
    lines,
    payments,
    totals,
    paid_cents: paid,
    balance_cents: row.status === "void" ? 0 : totals.total_cents - paid,
  };
}

function writeLines(db: Db, invoiceId: number, lines: NewLine[]) {
  db.prepare("DELETE FROM line_items WHERE invoice_id = ?").run(invoiceId);
  const insert = db.prepare(
    "INSERT INTO line_items (invoice_id, position, description, quantity, unit_price_cents, tax_code) VALUES (?, ?, ?, ?, ?, ?)",
  );
  lines.forEach((l, i) => insert.run(invoiceId, i + 1, l.description, l.quantity, l.unit_price_cents, l.tax_code));
}

export function logStatus(db: Db, invoiceId: number, from: InvoiceStatus | null, to: InvoiceStatus) {
  db.prepare("INSERT INTO audit_log (invoice_id, from_status, to_status) VALUES (?, ?, ?)").run(invoiceId, from, to);
}

export function createInvoice(
  db: Db,
  input: { customer_id: number; issue_date: string; lines: NewLine[]; discount: Discount; notes?: string },
): Invoice {
  const customer = getCustomer(db, input.customer_id);
  const [dtype, dvalue] = fromDiscount(input.discount);
  const id = db.transaction(() => {
    const info = db
      .prepare(
        "INSERT INTO invoices (customer_id, issue_date, due_date, discount_type, discount_value, notes) VALUES (?, ?, ?, ?, ?, ?)",
      )
      .run(customer.id, input.issue_date, dueDate(input.issue_date, customer.terms_days), dtype, dvalue, input.notes ?? null);
    const newId = Number(info.lastInsertRowid);
    writeLines(db, newId, input.lines);
    logStatus(db, newId, null, "draft");
    return newId;
  })();
  return getInvoice(db, id);
}

export function updateDraft(
  db: Db,
  id: number,
  patch: { issue_date?: string; lines?: NewLine[]; discount?: Discount; notes?: string },
): Invoice {
  const inv = getInvoice(db, id);
  if (inv.status !== "draft") throw conflict("only draft invoices can be edited");
  const customer = getCustomer(db, inv.customer_id);
  db.transaction(() => {
    if (patch.issue_date) {
      db.prepare("UPDATE invoices SET issue_date = ?, due_date = ? WHERE id = ?").run(
        patch.issue_date,
        dueDate(patch.issue_date, customer.terms_days),
        id,
      );
    }
    if (patch.discount) {
      const [dtype, dvalue] = fromDiscount(patch.discount);
      db.prepare("UPDATE invoices SET discount_type = ?, discount_value = ? WHERE id = ?").run(dtype, dvalue, id);
    }
    if (patch.notes !== undefined) db.prepare("UPDATE invoices SET notes = ? WHERE id = ?").run(patch.notes, id);
    if (patch.lines) writeLines(db, id, patch.lines);
  })();
  return getInvoice(db, id);
}

export function sendInvoice(db: Db, id: number): Invoice {
  const inv = getInvoice(db, id);
  if (inv.status !== "draft") throw conflict(`cannot send an invoice that is ${inv.status}`);
  if (inv.totals.total_cents <= 0) throw conflict("cannot send an invoice with a zero total");
  db.transaction(() => {
    const number = nextInvoiceNumber(db, inv.issue_date);
    db.prepare("UPDATE invoices SET status = 'sent', number = ? WHERE id = ?").run(number, id);
    logStatus(db, id, "draft", "sent");
  })();
  return getInvoice(db, id);
}

export function voidInvoice(db: Db, id: number): Invoice {
  const inv = getInvoice(db, id);
  if (inv.status === "void") return inv;
  if (inv.payments.length > 0) throw conflict("cannot void an invoice that has payments");
  if (inv.status !== "draft" && inv.status !== "sent") throw conflict(`cannot void an invoice that is ${inv.status}`);
  db.transaction(() => {
    db.prepare("UPDATE invoices SET status = 'void' WHERE id = ?").run(id);
    logStatus(db, id, inv.status, "void");
  })();
  return getInvoice(db, id);
}

export interface InvoiceFilter {
  status?: InvoiceStatus;
  customer_id?: number;
  from?: string;
  to?: string;
}

export function listInvoices(db: Db, f: InvoiceFilter, page: number, pageSize: number) {
  const where: string[] = [];
  const params: (string | number)[] = [];
  if (f.status) { where.push("i.status = ?"); params.push(f.status); }
  if (f.customer_id) { where.push("i.customer_id = ?"); params.push(f.customer_id); }
  if (f.from) { where.push("i.issue_date >= ?"); params.push(f.from); }
  if (f.to) { where.push("i.issue_date <= ?"); params.push(f.to); }
  const clause = where.length ? `WHERE ${where.join(" AND ")}` : "";
  const total = (db.prepare(`SELECT COUNT(*) AS n FROM invoices i ${clause}`).get(...params) as { n: number }).n;
  const ids = db
    .prepare(`SELECT i.id FROM invoices i ${clause} ORDER BY i.issue_date DESC, i.id DESC LIMIT ? OFFSET ?`)
    .all(...params, pageSize, (page - 1) * pageSize) as { id: number }[];
  // TODO: this loads each invoice separately; fine for one page.
  const items = ids.map(({ id }) => {
    const inv = getInvoice(db, id);
    return {
      id: inv.id,
      number: inv.number,
      status: inv.status,
      customer_id: inv.customer_id,
      customer_name: inv.customer_name,
      issue_date: inv.issue_date,
      due_date: inv.due_date,
      total_cents: inv.totals.total_cents,
      balance_cents: inv.balance_cents,
    };
  });
  return { items, page, pageSize, total };
}
