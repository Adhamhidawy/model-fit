#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# reference solution
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/repo/payments.ts b/server/repo/payments.ts
index 5352799..3dc15be 100644
--- a/server/repo/payments.ts
+++ b/server/repo/payments.ts
@@ -27,7 +27,7 @@ export function recordPayment(
       p.method,
       p.reference ?? null,
     );
-    const balance = inv.totals.total_cents - inv.paid_cents;
+    const balance = inv.balance_cents - p.amount_cents;
     const next: InvoiceStatus = balance === 0 ? "paid" : "partially_paid";
     if (next !== inv.status) {
       db.prepare("UPDATE invoices SET status = ? WHERE id = ?").run(next, invoiceId);
PATCH_EOF
