import { computeTotals, type RateTable } from "../../server/lib/totals";

const CA: RateTable = { standard: 725, reduced: 0, exempt: 0 };
const DE: RateTable = { standard: 1900, reduced: 700, exempt: 0 };

describe("computeTotals", () => {
  it("taxes each line at its own rate", () => {
    const t = computeTotals(
      [
        { quantity: 1, unit_price_cents: 10_000, tax_code: "standard" },
        { quantity: 2, unit_price_cents: 2_500, tax_code: "reduced" },
      ],
      { type: "none" },
      DE,
      false,
    );
    expect(t.subtotal_cents).toBe(15_000);
    expect(t.tax_cents).toBe(1900 + 350);
    expect(t.total_cents).toBe(17_250);
  });

  it("applies a percent discount before tax", () => {
    const t = computeTotals([{ quantity: 1, unit_price_cents: 10_000, tax_code: "standard" }], { type: "percent", basis_points: 1000 }, CA, false);
    expect(t.discount_cents).toBe(1000);
    expect(t.tax_cents).toBe(653); // 7.25% of 90.00 = 6.525 -> 6.53
    expect(t.total_cents).toBe(9653);
  });

  it("spreads the discount across lines so line discounts add up", () => {
    const t = computeTotals(
      [
        { quantity: 1, unit_price_cents: 3333, tax_code: "standard" },
        { quantity: 1, unit_price_cents: 3333, tax_code: "standard" },
        { quantity: 1, unit_price_cents: 3334, tax_code: "standard" },
      ],
      { type: "fixed", amount_cents: 1000 },
      CA,
      false,
    );
    expect(t.lines.map((l) => l.discount_cents).reduce((a, b) => a + b, 0)).toBe(1000);
  });

  it("charges no tax to exempt customers", () => {
    const t = computeTotals([{ quantity: 3, unit_price_cents: 1999, tax_code: "standard" }], { type: "none" }, CA, true);
    expect(t.tax_cents).toBe(0);
    expect(t.total_cents).toBe(5997);
  });
});
