#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 01-remainder-to-largest-line
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/lib/totals.ts b/server/lib/totals.ts
index 1cdec5a..acbda78 100644
--- a/server/lib/totals.ts
+++ b/server/lib/totals.ts
@@ -50,17 +50,15 @@ export function computeTotals(
   if (discount.type === "percent") discountTotal = applyBasisPoints(subtotal, discount.basis_points);
   if (discount.type === "fixed") discountTotal = Math.min(discount.amount_cents, subtotal);
 
-  const lineDiscounts: Cents[] = [];
-  let allocated = 0;
-  gross.forEach((g, i) => {
-    if (i === gross.length - 1) {
-      lineDiscounts.push(discountTotal - allocated);
-    } else {
-      const share = subtotal === 0 ? 0 : Math.floor((discountTotal * g) / subtotal);
-      lineDiscounts.push(share);
-      allocated += share;
-    }
-  });
+  const lineDiscounts: Cents[] = gross.map((g) => (subtotal === 0 ? 0 : Math.floor((discountTotal * g) / subtotal)));
+  const left = discountTotal - sum(lineDiscounts);
+  if (left > 0) {
+    let target = 0;
+    gross.forEach((g, i) => {
+      if (g > gross[target]) target = i;
+    });
+    lineDiscounts[target] += left;
+  }
 
   const lineTotals: LineTotals[] = lines.map((l, i) => {
     const net = gross[i] - lineDiscounts[i];
diff --git a/web/src/lib/totals.ts b/web/src/lib/totals.ts
index f350dfe..5c7b05d 100644
--- a/web/src/lib/totals.ts
+++ b/web/src/lib/totals.ts
@@ -32,17 +32,15 @@ export function computeTotals(lines: LineInput[], discount: Discount, rates: Rat
   if (discount.type === "percent") discountTotal = applyBasisPoints(subtotal, discount.basis_points);
   if (discount.type === "fixed") discountTotal = Math.min(discount.amount_cents, subtotal);
 
-  const lineDiscounts: number[] = [];
-  let allocated = 0;
-  gross.forEach((g, i) => {
-    if (i === gross.length - 1) {
-      lineDiscounts.push(discountTotal - allocated);
-    } else {
-      const share = subtotal === 0 ? 0 : Math.floor((discountTotal * g) / subtotal);
-      lineDiscounts.push(share);
-      allocated += share;
-    }
-  });
+  const lineDiscounts: number[] = gross.map((g) => (subtotal === 0 ? 0 : Math.floor((discountTotal * g) / subtotal)));
+  const left = discountTotal - sum(lineDiscounts);
+  if (left > 0) {
+    let target = 0;
+    gross.forEach((g, i) => {
+      if (g > gross[target]) target = i;
+    });
+    lineDiscounts[target] += left;
+  }
 
   const lineTotals = lines.map((l, i) => {
     const net = gross[i] - lineDiscounts[i];
PATCH_EOF
