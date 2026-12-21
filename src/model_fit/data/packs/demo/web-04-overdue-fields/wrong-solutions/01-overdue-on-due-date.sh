#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 01-overdue-on-due-date
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/repo/invoices.ts b/server/repo/invoices.ts
index 2e0045c..1a0f9fd 100644
--- a/server/repo/invoices.ts
+++ b/server/repo/invoices.ts
@@ -1,5 +1,5 @@
 import type { Db } from "../db";
-import { dueDate } from "../lib/dates";
+import { daysBetween, dueDate } from "../lib/dates";
 import { conflict, notFound } from "../lib/errors";
 import { computeTotals, type Discount, type InvoiceTotals, type RateTable, type TaxCode } from "../lib/totals";
 import { nextInvoiceNumber } from "../lib/numbering";
@@ -187,7 +187,7 @@ export interface InvoiceFilter {
   to?: string;
 }
 
-export function listInvoices(db: Db, f: InvoiceFilter, page: number, pageSize: number) {
+export function listInvoices(db: Db, f: InvoiceFilter, page: number, pageSize: number, asOf: string) {
   const where: string[] = [];
   const params: (string | number)[] = [];
   if (f.status) { where.push("i.status = ?"); params.push(f.status); }
@@ -202,6 +202,8 @@ export function listInvoices(db: Db, f: InvoiceFilter, page: number, pageSize: n
   // TODO: this loads each invoice separately; fine for one page.
   const items = ids.map(({ id }) => {
     const inv = getInvoice(db, id);
+    const late = daysBetween(inv.due_date, asOf);
+    const overdue = (inv.status === "sent" || inv.status === "partially_paid") && late >= 0;
     return {
       id: inv.id,
       number: inv.number,
@@ -212,6 +214,8 @@ export function listInvoices(db: Db, f: InvoiceFilter, page: number, pageSize: n
       due_date: inv.due_date,
       total_cents: inv.totals.total_cents,
       balance_cents: inv.balance_cents,
+      overdue,
+      days_overdue: overdue ? Math.max(late, 0) : 0,
     };
   });
   return { items, page, pageSize, total };
diff --git a/server/routes/invoices.ts b/server/routes/invoices.ts
index 02c1d30..8e60e6e 100644
--- a/server/routes/invoices.ts
+++ b/server/routes/invoices.ts
@@ -3,6 +3,7 @@ import { z } from "zod";
 import type { Db } from "../db";
 import { createInvoice, getInvoice, listInvoices, sendInvoice, updateDraft, voidInvoice } from "../repo/invoices";
 import { recordPayment } from "../repo/payments";
+import { todayUtc } from "../lib/dates";
 import { invoiceInput, invoicePatch, isoDate, pageQuery, paymentInput } from "../lib/validation";
 
 const listQuery = pageQuery.extend({
@@ -10,6 +11,7 @@ const listQuery = pageQuery.extend({
   customerId: z.coerce.number().int().positive().optional(),
   from: isoDate.optional(),
   to: isoDate.optional(),
+  as_of: isoDate.optional(),
 });
 
 const idParam = z.coerce.number().int().positive();
@@ -19,7 +21,9 @@ export function invoiceRoutes(db: Db): Router {
 
   r.get("/", (req, res) => {
     const q = listQuery.parse(req.query);
-    res.json(listInvoices(db, { status: q.status, customer_id: q.customerId, from: q.from, to: q.to }, q.page, q.pageSize));
+    res.json(
+      listInvoices(db, { status: q.status, customer_id: q.customerId, from: q.from, to: q.to }, q.page, q.pageSize, q.as_of ?? todayUtc()),
+    );
   });
 
   r.post("/", (req, res) => {
PATCH_EOF
