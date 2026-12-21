#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 01-parse-utc-but-add-local
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/lib/dates.ts b/server/lib/dates.ts
index 0316162..c34c16d 100644
--- a/server/lib/dates.ts
+++ b/server/lib/dates.ts
@@ -10,7 +10,7 @@ export function isIsoDate(s: string): boolean {
 }
 
 export function addDays(date: string, days: number): string {
-  const d = new Date(`${date}T00:00:00`);
+  const d = new Date(`${date}T00:00:00Z`);
   d.setDate(d.getDate() + days);
   return d.toISOString().slice(0, 10);
 }
PATCH_EOF
