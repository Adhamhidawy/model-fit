#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 01-restart-on-year-change
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/lib/numbering.ts b/server/lib/numbering.ts
index 33b1e53..10d526d 100644
--- a/server/lib/numbering.ts
+++ b/server/lib/numbering.ts
@@ -14,6 +14,9 @@ export function nextInvoiceNumber(db: Db, issueDate: string): string {
        WHERE number IS NOT NULL`,
     )
     .get() as { last: number | null };
-  const last = row.last ?? 0;
+  const prev = db.prepare("SELECT number FROM invoices WHERE number IS NOT NULL ORDER BY id DESC LIMIT 1").get() as
+    | { number: string }
+    | undefined;
+  const last = prev && prev.number.slice(4, 8) !== year ? 0 : (row.last ?? 0);
   return `INV-${year}-${String(last + 1).padStart(4, "0")}`;
 }
PATCH_EOF
