#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 02-created-year
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/lib/numbering.ts b/server/lib/numbering.ts
index 33b1e53..4256d63 100644
--- a/server/lib/numbering.ts
+++ b/server/lib/numbering.ts
@@ -11,7 +11,7 @@ export function nextInvoiceNumber(db: Db, issueDate: string): string {
   const row = db
     .prepare(
       `SELECT MAX(CAST(substr(number, 10) AS INTEGER)) AS last FROM invoices
-       WHERE number IS NOT NULL`,
+       WHERE number IS NOT NULL AND strftime('%Y', created_at) = strftime('%Y', 'now')`,
     )
     .get() as { last: number | null };
   const last = row.last ?? 0;
PATCH_EOF
