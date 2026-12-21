import { applyBasisPoints, sum, type Cents } from "./money";

export type TaxCode = "standard" | "reduced" | "exempt";

export interface LineInput {
  quantity: number;
  unit_price_cents: Cents;
  tax_code: TaxCode;
}

export type Discount =
  | { type: "none" }
  | { type: "percent"; basis_points: number }
  | { type: "fixed"; amount_cents: Cents };

export interface LineTotals {
  gross_cents: Cents;
  discount_cents: Cents;
  net_cents: Cents;
  tax_cents: Cents;
}

export interface InvoiceTotals {
  subtotal_cents: Cents;
  discount_cents: Cents;
  tax_cents: Cents;
  total_cents: Cents;
  lines: LineTotals[];
}

/** Tax rates in basis points for one region, by tax code. */
export type RateTable = Record<TaxCode, number>;

/**
 * Invoice totals. The discount comes off the subtotal before tax and is spread
 * across lines in proportion to each line's gross amount; the last line takes the
 * rounding remainder so the line discounts add up exactly. Tax is computed per line
 * on the discounted amount, rounded half up. Exempt customers pay no tax.
 */
export function computeTotals(
  lines: LineInput[],
  discount: Discount,
  rates: RateTable,
  taxExempt: boolean,
): InvoiceTotals {
  const gross = lines.map((l) => l.quantity * l.unit_price_cents);
  const subtotal = sum(gross);

  let discountTotal = 0;
  if (discount.type === "percent") discountTotal = applyBasisPoints(subtotal, discount.basis_points);
  if (discount.type === "fixed") discountTotal = Math.min(discount.amount_cents, subtotal);

  const lineDiscounts: Cents[] = [];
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

  const lineTotals: LineTotals[] = lines.map((l, i) => {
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
