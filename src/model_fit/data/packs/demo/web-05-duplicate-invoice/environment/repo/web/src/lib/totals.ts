// Client-side copy of the invoice totals so the form can show live totals while editing.
// Keep in sync with server/lib/totals.ts.

export type TaxCode = "standard" | "reduced" | "exempt";

export interface LineInput {
  quantity: number;
  unit_price_cents: number;
  tax_code: TaxCode;
}

export type Discount =
  | { type: "none" }
  | { type: "percent"; basis_points: number }
  | { type: "fixed"; amount_cents: number };

export type RateTable = Record<TaxCode, number>;

function applyBasisPoints(amount: number, basisPoints: number): number {
  return Math.floor((amount * basisPoints + 5000) / 10000);
}

function sum(values: number[]): number {
  return values.reduce((acc, v) => acc + v, 0);
}

export function computeTotals(lines: LineInput[], discount: Discount, rates: RateTable, taxExempt: boolean) {
  const gross = lines.map((l) => l.quantity * l.unit_price_cents);
  const subtotal = sum(gross);

  let discountTotal = 0;
  if (discount.type === "percent") discountTotal = applyBasisPoints(subtotal, discount.basis_points);
  if (discount.type === "fixed") discountTotal = Math.min(discount.amount_cents, subtotal);

  const lineDiscounts: number[] = [];
  let allocated = 0;
  gross.forEach((g, i) => {
    if (i === gross.length - 1) {
      lineDiscounts.push(discountTotal - allocated);
    } else {
      const share = subtotal === 0 ? 0 : Math.floor((discountTotal * g) / subtotal);
      lineDiscounts.push(share);
      allocated += share;
    }
  });

  const lineTotals = lines.map((l, i) => {
    const net = gross[i] - lineDiscounts[i];
    const rate = taxExempt ? 0 : rates[l.tax_code];
    return { gross_cents: gross[i], discount_cents: lineDiscounts[i], net_cents: net, tax_cents: applyBasisPoints(net, rate) };
  });

  const tax = sum(lineTotals.map((l) => l.tax_cents));
  return {
    subtotal_cents: subtotal,
    discount_cents: discountTotal,
    tax_cents: tax,
    total_cents: subtotal - discountTotal + tax,
    lines: lineTotals,
  };
}
