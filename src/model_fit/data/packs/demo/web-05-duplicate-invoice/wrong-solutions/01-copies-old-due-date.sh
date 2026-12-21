#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 01-copies-old-due-date
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/repo/invoices.ts b/server/repo/invoices.ts
index 2e0045c..78e8232 100644
--- a/server/repo/invoices.ts
+++ b/server/repo/invoices.ts
@@ -216,3 +216,21 @@ export function listInvoices(db: Db, f: InvoiceFilter, page: number, pageSize: n
   });
   return { items, page, pageSize, total };
 }
+
+export function duplicateInvoice(db: Db, sourceId: number, issueDate: string): Invoice {
+  const src = getInvoice(db, sourceId);
+  const copy = createInvoice(db, {
+    customer_id: src.customer_id,
+    issue_date: issueDate,
+    lines: src.lines.map((l) => ({
+      description: l.description,
+      quantity: l.quantity,
+      unit_price_cents: l.unit_price_cents,
+      tax_code: l.tax_code,
+    })),
+    discount: toDiscount(src),
+    notes: src.notes ?? undefined,
+  }).id;
+  db.prepare("UPDATE invoices SET due_date = ? WHERE id = ?").run(src.due_date, copy);
+  return getInvoice(db, copy);
+}
diff --git a/server/routes/invoices.ts b/server/routes/invoices.ts
index 02c1d30..559f815 100644
--- a/server/routes/invoices.ts
+++ b/server/routes/invoices.ts
@@ -1,7 +1,7 @@
 import { Router } from "express";
 import { z } from "zod";
 import type { Db } from "../db";
-import { createInvoice, getInvoice, listInvoices, sendInvoice, updateDraft, voidInvoice } from "../repo/invoices";
+import { createInvoice, duplicateInvoice, getInvoice, listInvoices, sendInvoice, updateDraft, voidInvoice } from "../repo/invoices";
 import { recordPayment } from "../repo/payments";
 import { invoiceInput, invoicePatch, isoDate, pageQuery, paymentInput } from "../lib/validation";
 
@@ -34,6 +34,11 @@ export function invoiceRoutes(db: Db): Router {
     res.json(updateDraft(db, idParam.parse(req.params.id), invoicePatch.parse(req.body)));
   });
 
+  r.post("/:id/duplicate", (req, res) => {
+    const { issue_date } = z.object({ issue_date: isoDate }).parse(req.body ?? {});
+    res.status(201).json(duplicateInvoice(db, idParam.parse(req.params.id), issue_date));
+  });
+
   r.post("/:id/send", (req, res) => {
     res.json(sendInvoice(db, idParam.parse(req.params.id)));
   });
PATCH_EOF
