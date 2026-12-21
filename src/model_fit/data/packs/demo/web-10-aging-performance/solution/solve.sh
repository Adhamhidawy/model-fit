#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# reference solution
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/repo/reports.ts b/server/repo/reports.ts
index 59dc9b8..2af748c 100644
--- a/server/repo/reports.ts
+++ b/server/repo/reports.ts
@@ -1,6 +1,7 @@
 import type { Db } from "../db";
 import { daysBetween, monthKey } from "../lib/dates";
-import { getInvoice } from "./invoices";
+import { ratesFor, toDiscount, type InvoiceRow } from "./invoices";
+import { computeTotals, type LineInput, type RateTable, type TaxCode } from "../lib/totals";
 
 export interface AgingBucket {
   label: "current" | "1-30" | "31-60" | "61-90" | "90+";
@@ -21,13 +22,37 @@ export function agingReport(db: Db, asOf: string): AgingBucket[] {
     { label: "61-90", count: 0, balance_cents: 0 },
     { label: "90+", count: 0, balance_cents: 0 },
   ];
-  const ids = db
-    .prepare("SELECT id FROM invoices WHERE status IN ('sent', 'partially_paid', 'paid') AND issue_date <= ?")
-    .all(asOf) as { id: number }[];
-  for (const { id } of ids) {
-    const inv = getInvoice(db, id);
-    const paidByThen = inv.payments.filter((p) => p.paid_on <= asOf).reduce((a, p) => a + p.amount_cents, 0);
-    const open = inv.totals.total_cents - paidByThen;
+  const scope = "i.status IN ('sent', 'partially_paid', 'paid') AND i.issue_date <= ?";
+  const invoices = db
+    .prepare(
+      `SELECT i.id, i.due_date, i.discount_type, i.discount_value, c.region, c.tax_exempt
+       FROM invoices i JOIN customers c ON c.id = i.customer_id WHERE ${scope}`,
+    )
+    .all(asOf) as (Pick<InvoiceRow, "id" | "due_date" | "discount_type" | "discount_value"> & { region: string; tax_exempt: number })[];
+  const lines = db
+    .prepare(
+      `SELECT l.invoice_id, l.quantity, l.unit_price_cents, l.tax_code
+       FROM line_items l JOIN invoices i ON i.id = l.invoice_id WHERE ${scope} ORDER BY l.invoice_id, l.position`,
+    )
+    .all(asOf) as { invoice_id: number; quantity: number; unit_price_cents: number; tax_code: TaxCode }[];
+  const paid = db
+    .prepare(
+      `SELECT p.invoice_id, SUM(p.amount_cents) AS paid FROM payments p JOIN invoices i ON i.id = p.invoice_id
+       WHERE ${scope} AND p.paid_on <= ? GROUP BY p.invoice_id`,
+    )
+    .all(asOf, asOf) as { invoice_id: number; paid: number }[];
+  const linesBy = new Map<number, LineInput[]>();
+  for (const l of lines) {
+    const list = linesBy.get(l.invoice_id) ?? [];
+    list.push(l);
+    linesBy.set(l.invoice_id, list);
+  }
+  const paidBy = new Map(paid.map((p) => [p.invoice_id, p.paid]));
+  const rates = new Map<string, RateTable>();
+  for (const inv of invoices) {
+    if (!rates.has(inv.region)) rates.set(inv.region, ratesFor(db, inv.region));
+    const totals = computeTotals(linesBy.get(inv.id) ?? [], toDiscount(inv), rates.get(inv.region)!, inv.tax_exempt === 1);
+    const open = totals.total_cents - (paidBy.get(inv.id) ?? 0);
     if (open <= 0) continue;
     const late = daysBetween(inv.due_date, asOf);
     const b =
PATCH_EOF
