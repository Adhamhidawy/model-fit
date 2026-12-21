import { Router } from "express";
import { z } from "zod";
import type { Db } from "../db";
import { toCsv } from "../lib/csv";
import { isoDate } from "../lib/validation";
import { todayUtc } from "../lib/dates";
import { getInvoice } from "../repo/invoices";
import { agingReport, revenueByMonth } from "../repo/reports";

export function reportRoutes(db: Db): Router {
  const r = Router();

  r.get("/aging", (req, res) => {
    const asOf = isoDate.default(todayUtc()).parse(req.query.as_of);
    res.json({ as_of: asOf, buckets: agingReport(db, asOf) });
  });

  r.get("/revenue", (req, res) => {
    const year = z.coerce.number().int().min(2000).max(2100).parse(req.query.year);
    res.json({ year, months: revenueByMonth(db, year) });
  });

  // Invoices as CSV, oldest first. Amounts are in cents so spreadsheets don't round them.
  r.get("/invoices.csv", (req, res) => {
    const status = z.enum(["draft", "sent", "partially_paid", "paid", "void"]).optional().parse(req.query.status);
    const ids = db
      .prepare(`SELECT id FROM invoices ${status ? "WHERE status = ?" : ""} ORDER BY issue_date, id`)
      .all(...(status ? [status] : [])) as { id: number }[];
    const rows = ids.map(({ id }) => {
      const inv = getInvoice(db, id);
      return [inv.number ?? "", inv.status, inv.customer_name, inv.issue_date, inv.due_date, inv.totals.total_cents, inv.balance_cents, inv.notes ?? ""];
    });
    res
      .type("text/csv")
      .send(toCsv(["number", "status", "customer", "issue_date", "due_date", "total_cents", "balance_cents", "notes"], rows));
  });

  return r;
}
