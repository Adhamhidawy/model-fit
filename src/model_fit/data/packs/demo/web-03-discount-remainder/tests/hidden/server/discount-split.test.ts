// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { computeTotals as serverTotals, type Discount, type LineInput, type RateTable } from "../../../server/lib/totals";
import { computeTotals as webTotals } from "../../../web/src/lib/totals";

// Both copies of computeTotals: the server one and the browser one used by the invoice form preview.
type Totals = ReturnType<typeof serverTotals>;
type Impl = (lines: LineInput[], discount: Discount, rates: RateTable, taxExempt: boolean) => Totals;
const IMPLS: Array<[string, Impl]> = [
  ["server/lib/totals", serverTotals],
  ["web/src/lib/totals", webTotals as Impl],
];

const CA: RateTable = { standard: 725, reduced: 0, exempt: 0 };
const DE: RateTable = { standard: 1900, reduced: 700, exempt: 0 };
const NONE: RateTable = { standard: 0, reduced: 0, exempt: 0 };

/** Lines with quantity 1 at the given unit prices, standard tax code. */
function ones(prices: number[]): LineInput[] {
  return prices.map((p) => ({ quantity: 1, unit_price_cents: p, tax_code: "standard" as const }));
}

function fixed(amount_cents: number): Discount {
  return { type: "fixed", amount_cents };
}

function lineDiscounts(t: Totals): number[] {
  return t.lines.map((l) => l.discount_cents);
}

// Percent case shared by two tests: grosses 1234, 2×567=1134, 4321, 5×99=495.
const PERCENT_LINES: LineInput[] = [
  { quantity: 1, unit_price_cents: 1234, tax_code: "standard" },
  { quantity: 2, unit_price_cents: 567, tax_code: "reduced" },
  { quantity: 1, unit_price_cents: 4321, tax_code: "standard" },
  { quantity: 5, unit_price_cents: 99, tax_code: "exempt" },
];
const PERCENT_DISCOUNT: Discount = { type: "percent", basis_points: 1750 };

describe("discount split across lines (largest-remainder method)", () => {
  // checks: "An invoice with lines of $0.02, $0.02, and a free $0.00 line, and a fixed discount of $0.03, shows a discount of -$0.01 against the free line, so that line's net amount is negative."
  it("splits a fixed $0.03 over $0.02, $0.02, $0.00 without a negative discount on the free line", () => {
    // subtotal 4, discount 3.
    // floor: 3×2/4 = 1 r2, 3×2/4 = 1 r2, 3×0/4 = 0 r0 -> 1+1+0 = 2, 1 cent left.
    // Largest remainders: lines 0 and 1 tie at 2 -> earlier line 0 gets it -> [2, 1, 0].
    for (const [name, computeTotals] of IMPLS) {
      const t = computeTotals(ones([2, 2, 0]), fixed(3), CA, false);
      expect(lineDiscounts(t), name).toEqual([2, 1, 0]);
      expect(t.lines.map((l) => l.net_cents), name).toEqual([0, 1, 0]);
      expect(t.subtotal_cents, name).toBe(4);
      expect(t.discount_cents, name).toBe(3);
      expect(t.tax_cents, name).toBe(0); // 7.25% of 0, 1, 0 cents rounds to 0 each
      expect(t.total_cents, name).toBe(1);
    }
  });

  // checks: "Each line first gets `floor(discount × line gross ÷ subtotal)` cents, where line gross is quantity × unit price."
  it("gives each line its floored share of a percent discount, using quantity × unit price as the line gross", () => {
    // gross: 1×1234 = 1234, 2×567 = 1134, 1×4321 = 4321, 5×99 = 495; subtotal 7184.
    // 17.5% of 7184 = 1257.2 -> (7184×1750 + 5000) / 10000 = 1257.7, floor -> 1257.
    // floor(1257×1234/7184) = floor(1551138/7184) = 215 r6578
    // floor(1257×1134/7184) = floor(1425438/7184) = 198 r3006
    // floor(1257×4321/7184) = floor(5431497/7184) = 756 r393
    // floor(1257×495/7184)  = floor(622215/7184)  = 86  r4391
    // 215+198+756+86 = 1255 -> 2 cents left -> largest remainders 6578 (line 0), 4391 (line 3).
    // -> [216, 198, 756, 87]
    for (const [name, computeTotals] of IMPLS) {
      const t = computeTotals(PERCENT_LINES, PERCENT_DISCOUNT, NONE, false);
      expect(t.lines.map((l) => l.gross_cents), name).toEqual([1234, 1134, 4321, 495]);
      expect(t.subtotal_cents, name).toBe(7184);
      expect(t.discount_cents, name).toBe(1257);
      expect(lineDiscounts(t), name).toEqual([216, 198, 756, 87]);
    }
  });

  // checks: "The cents still left over go out one at a time, one per line, to the lines with the largest remainders from that division (the part `floor` dropped)."
  it("hands the leftover cents to the lines with the largest remainders, not the largest or the last line", () => {
    // gross 700, 100, 50, 150; subtotal 1000; fixed discount 9.
    // 9×700/1000 = 6 r300, 9×100/1000 = 0 r900, 9×50/1000 = 0 r450, 9×150/1000 = 1 r350
    // floors 6+0+0+1 = 7 -> 2 cents left -> remainders 900 (line 1), 450 (line 2).
    // -> [6, 1, 1, 1]  (largest line 0 and last line 3 get no extra cent)
    for (const [name, computeTotals] of IMPLS) {
      const t = computeTotals(ones([700, 100, 50, 150]), fixed(9), CA, false);
      expect(lineDiscounts(t), name).toEqual([6, 1, 1, 1]);
    }
  });

  // checks: "If two lines have equal remainders, the earlier line comes first."
  it("breaks equal remainders in favour of the earlier line", () => {
    for (const [name, computeTotals] of IMPLS) {
      // 3 × 100, discount 100: each 100×100/300 = 33 r100; 99 given, 1 left -> line 0 -> [34, 33, 33].
      expect(lineDiscounts(computeTotals(ones([100, 100, 100]), fixed(100), CA, false)), name).toEqual([34, 33, 33]);
      // 3 × 100, discount 200: each 200×100/300 = 66 r200; 198 given, 2 left -> lines 0, 1 -> [67, 67, 66].
      expect(lineDiscounts(computeTotals(ones([100, 100, 100]), fixed(200), CA, false)), name).toEqual([67, 67, 66]);
      // gross 1, 3, discount 2: 2×1/4 = 0 r2, 2×3/4 = 1 r2; 1 given, 1 left; tie -> line 0 -> [1, 1].
      expect(lineDiscounts(computeTotals(ones([1, 3]), fixed(2), CA, false)), name).toEqual([1, 1]);
    }
  });

  // checks: "no line ever gets more than one extra cent"
  it("gives several lines one extra cent each and never more than one", () => {
    // gross 10, 20, 30, 40, 50, 60; subtotal 210; fixed discount 10.
    // 100/210 = 0 r100, 200/210 = 0 r200, 300/210 = 1 r90, 400/210 = 1 r190, 500/210 = 2 r80, 600/210 = 2 r180
    // floors 0+0+1+1+2+2 = 6 -> 4 cents left -> remainders 200 (l1), 190 (l3), 180 (l5), 100 (l0).
    // -> [0+1, 0+1, 1, 1+1, 2, 2+1] = [1, 1, 1, 2, 2, 3]
    const gross = [10, 20, 30, 40, 50, 60];
    const floors = [0, 0, 1, 1, 2, 2];
    for (const [name, computeTotals] of IMPLS) {
      const t = computeTotals(ones(gross), fixed(10), CA, false);
      expect(lineDiscounts(t), name).toEqual([1, 1, 1, 2, 2, 3]);
      lineDiscounts(t).forEach((d, i) => {
        expect(d - floors[i], `${name} line ${i}`).toBeGreaterThanOrEqual(0);
        expect(d - floors[i], `${name} line ${i}`).toBeLessThanOrEqual(1);
      });
    }
  });

  // checks: "every line's discount stays between 0 and that line's gross amount"
  it("keeps every line's discount within its gross where one line could not absorb the whole leftover", () => {
    // gross 2×1 = 2, 1, 1, 1; subtotal 5; fixed discount 4.
    // 4×2/5 = 1 r3, 4×1/5 = 0 r4 (×3); floors 1 -> 3 cents left -> remainders 4,4,4 (lines 1, 2, 3).
    // -> [1, 1, 1, 1]. Putting all 3 leftover cents on any single line would exceed its gross (2 or 1).
    const lines: LineInput[] = [
      { quantity: 2, unit_price_cents: 1, tax_code: "standard" },
      ...ones([1, 1, 1]),
    ];
    for (const [name, computeTotals] of IMPLS) {
      const t = computeTotals(lines, fixed(4), CA, false);
      expect(lineDiscounts(t), name).toEqual([1, 1, 1, 1]);
      for (const l of t.lines) {
        expect(l.discount_cents, name).toBeGreaterThanOrEqual(0);
        expect(l.discount_cents, name).toBeLessThanOrEqual(l.gross_cents);
        expect(l.net_cents, name).toBeGreaterThanOrEqual(0);
      }
    }
  });

  // checks: "Nothing else about the totals changes (tax is still computed per line on the discounted amount, rounded half up)."
  it("still taxes each line on its discounted amount, rounded half up", () => {
    // Line discounts [216, 198, 756, 87] (see the percent test) -> nets 1018, 936, 3565, 408.
    // DE: standard 19%: 1018×0.19 = 193.42 -> 193; reduced 7%: 936×0.07 = 65.52 -> 66;
    //     standard 19%: 3565×0.19 = 677.35 -> 677; exempt 0% -> 0. Tax 193+66+677+0 = 936.
    // Total = 7184 - 1257 + 936 = 6863.
    for (const [name, computeTotals] of IMPLS) {
      const t = computeTotals(PERCENT_LINES, PERCENT_DISCOUNT, DE, false);
      expect(t.lines.map((l) => l.net_cents), name).toEqual([1018, 936, 3565, 408]);
      expect(t.lines.map((l) => l.tax_cents), name).toEqual([193, 66, 677, 0]);
      expect(t.tax_cents, name).toBe(936);
      expect(t.total_cents, name).toBe(6863);

      // Tax-exempt customer: same split, no tax, total = 7184 - 1257 = 5927.
      const exempt = computeTotals(PERCENT_LINES, PERCENT_DISCOUNT, DE, true);
      expect(lineDiscounts(exempt), name).toEqual([216, 198, 756, 87]);
      expect(exempt.tax_cents, name).toBe(0);
      expect(exempt.total_cents, name).toBe(5927);
    }
  });

  // checks: "the line discounts still add up exactly to the invoice discount"
  it("keeps the split exact and bounded on many generated invoices", () => {
    for (const { lines, discount, rates, taxExempt } of generatedInvoices()) {
      for (const [name, computeTotals] of IMPLS) {
        const t = computeTotals(lines, discount, rates, taxExempt);
        const gross = lines.map((l) => l.quantity * l.unit_price_cents);
        const subtotal = gross.reduce((a, b) => a + b, 0);
        const label = `${name} ${JSON.stringify({ gross, discount })}`;
        expect(t.subtotal_cents, label).toBe(subtotal);
        expect(lineDiscounts(t).reduce((a, b) => a + b, 0), label).toBe(t.discount_cents);
        t.lines.forEach((l, i) => {
          const floor = Math.floor((t.discount_cents * gross[i]) / subtotal);
          expect(l.discount_cents, label).toBeGreaterThanOrEqual(0);
          expect(l.discount_cents, label).toBeLessThanOrEqual(gross[i]);
          expect([floor, floor + 1], label).toContain(l.discount_cents);
          expect(l.net_cents, label).toBe(gross[i] - l.discount_cents);
        });
      }
    }
  });

  // checks: "fix it there too, so both give identical results."
  it("returns identical results from the server and browser copies", () => {
    const cases: Array<[LineInput[], Discount]> = [
      [ones([2, 2, 0]), fixed(3)],
      [ones([700, 100, 50, 150]), fixed(9)],
      [ones([10, 20, 30, 40, 50, 60]), fixed(10)],
      [ones([100, 100, 100]), fixed(200)],
      [PERCENT_LINES, PERCENT_DISCOUNT],
    ];
    for (const [lines, discount] of cases) {
      for (const rates of [CA, DE]) {
        expect(webTotals(lines, discount, rates, false)).toEqual(serverTotals(lines, discount, rates, false));
      }
    }
    for (const { lines, discount, rates, taxExempt } of generatedInvoices()) {
      expect(webTotals(lines, discount, rates, taxExempt)).toEqual(serverTotals(lines, discount, rates, taxExempt));
    }
  });
});

/** Deterministic pseudo-random invoices (mulberry32, fixed seed); subtotal is always positive. */
function generatedInvoices(): Array<{ lines: LineInput[]; discount: Discount; rates: RateTable; taxExempt: boolean }> {
  let seed = 0x5eed1234;
  const rand = () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let x = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
  const int = (lo: number, hi: number) => lo + Math.floor(rand() * (hi - lo + 1));
  const codes = ["standard", "reduced", "exempt"] as const;

  const out: Array<{ lines: LineInput[]; discount: Discount; rates: RateTable; taxExempt: boolean }> = [];
  for (let n = 0; n < 300; n++) {
    const count = int(1, 8);
    const lines: LineInput[] = [];
    for (let i = 0; i < count; i++) {
      const price = rand() < 0.2 ? 0 : rand() < 0.5 ? int(1, 9) : int(1, 50_000);
      lines.push({ quantity: int(1, 6), unit_price_cents: price, tax_code: codes[int(0, 2)] });
    }
    if (lines.every((l) => l.unit_price_cents === 0)) lines[0].unit_price_cents = int(1, 500);
    const subtotal = lines.reduce((a, l) => a + l.quantity * l.unit_price_cents, 0);
    const discount: Discount =
      n % 2 === 0
        ? { type: "fixed", amount_cents: int(0, subtotal) }
        : { type: "percent", basis_points: int(0, 10_000) };
    out.push({ lines, discount, rates: n % 3 === 0 ? CA : DE, taxExempt: n % 7 === 0 });
  }
  return out;
}
