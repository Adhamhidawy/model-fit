#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# reference solution
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/lib/numbering.ts b/server/lib/numbering.ts
index 33b1e53..5c35a65 100644
--- a/server/lib/numbering.ts
+++ b/server/lib/numbering.ts
@@ -11,9 +11,9 @@ export function nextInvoiceNumber(db: Db, issueDate: string): string {
   const row = db
     .prepare(
       `SELECT MAX(CAST(substr(number, 10) AS INTEGER)) AS last FROM invoices
-       WHERE number IS NOT NULL`,
+       WHERE number LIKE ?`,
     )
-    .get() as { last: number | null };
+    .get(`INV-${year}-%`) as { last: number | null };
   const last = row.last ?? 0;
   return `INV-${year}-${String(last + 1).padStart(4, "0")}`;
 }
PATCH_EOF
