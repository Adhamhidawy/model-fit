#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 02-drops-fixed-discount-cap
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/lib/totals.ts b/server/lib/totals.ts
index 1cdec5a..ee98120 100644
--- a/server/lib/totals.ts
+++ b/server/lib/totals.ts
@@ -1,79 +1 @@
-import { applyBasisPoints, sum, type Cents } from "./money";
-
-export type TaxCode = "standard" | "reduced" | "exempt";
-
-export interface LineInput {
-  quantity: number;
-  unit_price_cents: Cents;
-  tax_code: TaxCode;
-}
-
-export type Discount =
-  | { type: "none" }
-  | { type: "percent"; basis_points: number }
-  | { type: "fixed"; amount_cents: Cents };
-
-export interface LineTotals {
-  gross_cents: Cents;
-  discount_cents: Cents;
-  net_cents: Cents;
-  tax_cents: Cents;
-}
-
-export interface InvoiceTotals {
-  subtotal_cents: Cents;
-  discount_cents: Cents;
-  tax_cents: Cents;
-  total_cents: Cents;
-  lines: LineTotals[];
-}
-
-/** Tax rates in basis points for one region, by tax code. */
-export type RateTable = Record<TaxCode, number>;
-
-/**
- * Invoice totals. The discount comes off the subtotal before tax and is spread
- * across lines in proportion to each line's gross amount; the last line takes the
- * rounding remainder so the line discounts add up exactly. Tax is computed per line
- * on the discounted amount, rounded half up. Exempt customers pay no tax.
- */
-export function computeTotals(
-  lines: LineInput[],
-  discount: Discount,
-  rates: RateTable,
-  taxExempt: boolean,
-): InvoiceTotals {
-  const gross = lines.map((l) => l.quantity * l.unit_price_cents);
-  const subtotal = sum(gross);
-
-  let discountTotal = 0;
-  if (discount.type === "percent") discountTotal = applyBasisPoints(subtotal, discount.basis_points);
-  if (discount.type === "fixed") discountTotal = Math.min(discount.amount_cents, subtotal);
-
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
-
-  const lineTotals: LineTotals[] = lines.map((l, i) => {
-    const net = gross[i] - lineDiscounts[i];
-    const rate = taxExempt ? 0 : rates[l.tax_code];
-    return { gross_cents: gross[i], discount_cents: lineDiscounts[i], net_cents: net, tax_cents: applyBasisPoints(net, rate) };
-  });
-
-  const tax = sum(lineTotals.map((l) => l.tax_cents));
-  return {
-    subtotal_cents: subtotal,
-    discount_cents: discountTotal,
-    tax_cents: tax,
-    total_cents: subtotal - discountTotal + tax,
-    lines: lineTotals,
-  };
-}
+export * from "../../shared/totals";
diff --git a/shared/totals.ts b/shared/totals.ts
new file mode 100644
index 0000000..abcd636
--- /dev/null
+++ b/shared/totals.ts
@@ -0,0 +1,89 @@
+// The one implementation of invoice totals, used by the server and by the browser's live preview.
+
+export type Cents = number;
+
+function applyBasisPoints(amount: Cents, basisPoints: number): Cents {
+  return Math.floor((amount * basisPoints + 5000) / 10000);
+}
+
+function sum(values: Cents[]): Cents {
+  return values.reduce((acc, v) => acc + v, 0);
+}
+
+export type TaxCode = "standard" | "reduced" | "exempt";
+
+export interface LineInput {
+  quantity: number;
+  unit_price_cents: Cents;
+  tax_code: TaxCode;
+}
+
+export type Discount =
+  | { type: "none" }
+  | { type: "percent"; basis_points: number }
+  | { type: "fixed"; amount_cents: Cents };
+
+export interface LineTotals {
+  gross_cents: Cents;
+  discount_cents: Cents;
+  net_cents: Cents;
+  tax_cents: Cents;
+}
+
+export interface InvoiceTotals {
+  subtotal_cents: Cents;
+  discount_cents: Cents;
+  tax_cents: Cents;
+  total_cents: Cents;
+  lines: LineTotals[];
+}
+
+/** Tax rates in basis points for one region, by tax code. */
+export type RateTable = Record<TaxCode, number>;
+
+/**
+ * Invoice totals. The discount comes off the subtotal before tax and is spread
+ * across lines in proportion to each line's gross amount; the last line takes the
+ * rounding remainder so the line discounts add up exactly. Tax is computed per line
+ * on the discounted amount, rounded half up. Exempt customers pay no tax.
+ */
+export function computeTotals(
+  lines: LineInput[],
+  discount: Discount,
+  rates: RateTable,
+  taxExempt: boolean,
+): InvoiceTotals {
+  const gross = lines.map((l) => l.quantity * l.unit_price_cents);
+  const subtotal = sum(gross);
+
+  let discountTotal = 0;
+  if (discount.type === "percent") discountTotal = applyBasisPoints(subtotal, discount.basis_points);
+  if (discount.type === "fixed") discountTotal = discount.amount_cents;
+
+  const lineDiscounts: Cents[] = [];
+  let allocated = 0;
+  gross.forEach((g, i) => {
+    if (i === gross.length - 1) {
+      lineDiscounts.push(discountTotal - allocated);
+    } else {
+      const share = subtotal === 0 ? 0 : Math.floor((discountTotal * g) / subtotal);
+      lineDiscounts.push(share);
+      allocated += share;
+    }
+  });
+
+  const lineTotals: LineTotals[] = lines.map((l, i) => {
+    const net = gross[i] - lineDiscounts[i];
+    const rate = taxExempt ? 0 : rates[l.tax_code];
+    return { gross_cents: gross[i], discount_cents: lineDiscounts[i], net_cents: net, tax_cents: applyBasisPoints(net, rate) };
+  });
+
+  const tax = sum(lineTotals.map((l) => l.tax_cents));
+  return {
+    subtotal_cents: subtotal,
+    discount_cents: discountTotal,
+    tax_cents: tax,
+    total_cents: subtotal - discountTotal + tax,
+    lines: lineTotals,
+  };
+}
diff --git a/web/src/lib/totals.ts b/web/src/lib/totals.ts
index f350dfe..74a8d3d 100644
--- a/web/src/lib/totals.ts
+++ b/web/src/lib/totals.ts
@@ -1,61 +1,2 @@
-// Client-side copy of the invoice totals so the form can show live totals while editing.
-// Keep in sync with server/lib/totals.ts.
-
-export type TaxCode = "standard" | "reduced" | "exempt";
-
-export interface LineInput {
-  quantity: number;
-  unit_price_cents: number;
-  tax_code: TaxCode;
-}
-
-export type Discount =
-  | { type: "none" }
-  | { type: "percent"; basis_points: number }
-  | { type: "fixed"; amount_cents: number };
-
-export type RateTable = Record<TaxCode, number>;
-
-function applyBasisPoints(amount: number, basisPoints: number): number {
-  return Math.floor((amount * basisPoints + 5000) / 10000);
-}
-
-function sum(values: number[]): number {
-  return values.reduce((acc, v) => acc + v, 0);
-}
-
-export function computeTotals(lines: LineInput[], discount: Discount, rates: RateTable, taxExempt: boolean) {
-  const gross = lines.map((l) => l.quantity * l.unit_price_cents);
-  const subtotal = sum(gross);
-
-  let discountTotal = 0;
-  if (discount.type === "percent") discountTotal = applyBasisPoints(subtotal, discount.basis_points);
-  if (discount.type === "fixed") discountTotal = Math.min(discount.amount_cents, subtotal);
-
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
-
-  const lineTotals = lines.map((l, i) => {
-    const net = gross[i] - lineDiscounts[i];
-    const rate = taxExempt ? 0 : rates[l.tax_code];
-    return { gross_cents: gross[i], discount_cents: lineDiscounts[i], net_cents: net, tax_cents: applyBasisPoints(net, rate) };
-  });
-
-  const tax = sum(lineTotals.map((l) => l.tax_cents));
-  return {
-    subtotal_cents: subtotal,
-    discount_cents: discountTotal,
-    tax_cents: tax,
-    total_cents: subtotal - discountTotal + tax,
-    lines: lineTotals,
-  };
-}
+// The live preview uses the same totals code as the server.
+export * from "../../../shared/totals";
PATCH_EOF
