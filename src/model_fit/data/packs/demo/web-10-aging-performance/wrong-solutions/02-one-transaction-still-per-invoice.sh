#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 02-one-transaction-still-per-invoice
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/repo/reports.ts b/server/repo/reports.ts
index 59dc9b8..1883cc7 100644
--- a/server/repo/reports.ts
+++ b/server/repo/reports.ts
@@ -24,8 +24,9 @@ export function agingReport(db: Db, asOf: string): AgingBucket[] {
   const ids = db
     .prepare("SELECT id FROM invoices WHERE status IN ('sent', 'partially_paid', 'paid') AND issue_date <= ?")
     .all(asOf) as { id: number }[];
-  for (const { id } of ids) {
-    const inv = getInvoice(db, id);
+  // Load everything in one transaction to avoid per-statement overhead.
+  const load = db.transaction((list: { id: number }[]) => list.map(({ id }) => getInvoice(db, id)));
+  for (const inv of load(ids)) {
     const paidByThen = inv.payments.filter((p) => p.paid_on <= asOf).reduce((a, p) => a + p.amount_cents, 0);
     const open = inv.totals.total_cents - paidByThen;
     if (open <= 0) continue;
PATCH_EOF
