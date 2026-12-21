// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
// Hidden acceptance tests for web-08-shared-totals: the new shared/totals.ts module.
// Fails on the starting code only because shared/totals.ts does not exist yet.
// Every expected object below was produced by running computeTotals from the starting
// code (the same values the old-paths file checks through server/ and web/).
import {
  computeTotals,
  type Discount,
  type InvoiceTotals,
  type LineInput,
  type LineTotals,
  type RateTable,
  type TaxCode,
} from "../../../shared/totals";
import { computeTotals as serverComputeTotals } from "../../../server/lib/totals";
import { computeTotals as webComputeTotals } from "../../../web/src/lib/totals";

const CA: RateTable = { standard: 725, reduced: 0, exempt: 0 };
const DE: RateTable = { standard: 1900, reduced: 700, exempt: 0 };
const FR: RateTable = { standard: 2000, reduced: 550, exempt: 0 };

const line = (quantity: number, unit_price_cents: number, tax_code: TaxCode): LineInput => ({
  quantity,
  unit_price_cents,
  tax_code,
});
const out = (gross_cents: number, discount_cents: number, net_cents: number, tax_cents: number): LineTotals => ({
  gross_cents,
  discount_cents,
  net_cents,
  tax_cents,
});

interface Case {
  name: string;
  lines: LineInput[];
  discount: Discount;
  rates: RateTable;
  taxExempt: boolean;
  expected: InvoiceTotals;
}

const NO_DISCOUNT: Case[] = [
  {
    name: "several lines, each tax code",
    lines: [line(2, 1250, "standard"), line(3, 999, "reduced"), line(1, 4000, "exempt"), line(5, 15, "standard")],
    discount: { type: "none" },
    rates: DE,
    taxExempt: false,
    expected: {
      subtotal_cents: 9572,
      discount_cents: 0,
      tax_cents: 699,
      total_cents: 10271,
      lines: [out(2500, 0, 2500, 475), out(2997, 0, 2997, 210), out(4000, 0, 4000, 0), out(75, 0, 75, 14)],
    },
  },
  {
    name: "half-cent tax rounded up on each line, not on the invoice total",
    lines: [line(1, 200, "standard"), line(2, 100, "standard"), line(1, 62, "standard"), line(1, 300, "reduced")],
    discount: { type: "none" },
    rates: CA,
    taxExempt: false,
    expected: {
      subtotal_cents: 762,
      discount_cents: 0,
      tax_cents: 34,
      total_cents: 796,
      lines: [out(200, 0, 200, 15), out(200, 0, 200, 15), out(62, 0, 62, 4), out(300, 0, 300, 0)],
    },
  },
];

const PERCENT: Case[] = [
  {
    name: "10% of 60.05 is 6.005, rounded up; spread by gross, last line takes the remainder",
    lines: [line(1, 3005, "standard"), line(2, 1000, "reduced"), line(1, 1000, "exempt")],
    discount: { type: "percent", basis_points: 1000 },
    rates: DE,
    taxExempt: false,
    expected: {
      subtotal_cents: 6005,
      discount_cents: 601,
      tax_cents: 640,
      total_cents: 6044,
      lines: [out(3005, 300, 2705, 514), out(2000, 200, 1800, 126), out(1000, 101, 899, 0)],
    },
  },
  {
    name: "100% discount",
    lines: [line(3, 1999, "standard"), line(1, 501, "reduced")],
    discount: { type: "percent", basis_points: 10000 },
    rates: FR,
    taxExempt: false,
    expected: {
      subtotal_cents: 6498,
      discount_cents: 6498,
      tax_cents: 0,
      total_cents: 0,
      lines: [out(5997, 5997, 0, 0), out(501, 501, 0, 0)],
    },
  },
];

const FIXED: Case[] = [
  {
    name: "below the subtotal, equal gross lines: remainder cent on the last line",
    lines: [line(1, 1001, "standard"), line(1, 1001, "reduced"), line(1, 1001, "standard")],
    discount: { type: "fixed", amount_cents: 1000 },
    rates: DE,
    taxExempt: false,
    expected: {
      subtotal_cents: 3003,
      discount_cents: 1000,
      tax_cents: 301,
      total_cents: 2304,
      lines: [out(1001, 333, 668, 127), out(1001, 333, 668, 47), out(1001, 334, 667, 127)],
    },
  },
  {
    name: "below the subtotal, half-cent tax on the discounted lines",
    lines: [line(1, 1000, "standard"), line(1, 200, "reduced")],
    discount: { type: "fixed", amount_cents: 300 },
    rates: DE,
    taxExempt: false,
    expected: {
      subtotal_cents: 1200,
      discount_cents: 300,
      tax_cents: 154,
      total_cents: 1054,
      lines: [out(1000, 250, 750, 143), out(200, 50, 150, 11)],
    },
  },
  {
    name: "below the subtotal, a tiny last line absorbs the remainder and goes below zero",
    lines: [line(1, 5000, "standard"), line(1, 3000, "reduced"), line(1, 1, "standard")],
    discount: { type: "fixed", amount_cents: 1000 },
    rates: DE,
    taxExempt: false,
    expected: {
      subtotal_cents: 8001,
      discount_cents: 1000,
      tax_cents: 1015,
      total_cents: 8016,
      lines: [out(5000, 624, 4376, 831), out(3000, 374, 2626, 184), out(1, 2, -1, 0)],
    },
  },
  {
    name: "below the subtotal, single line",
    lines: [line(4, 2499, "standard")],
    discount: { type: "fixed", amount_cents: 1999 },
    rates: CA,
    taxExempt: false,
    expected: {
      subtotal_cents: 9996,
      discount_cents: 1999,
      tax_cents: 580,
      total_cents: 8577,
      lines: [out(9996, 1999, 7997, 580)],
    },
  },
  {
    name: "equal to the subtotal",
    lines: [line(1, 700, "standard"), line(4, 75, "reduced")],
    discount: { type: "fixed", amount_cents: 1000 },
    rates: DE,
    taxExempt: false,
    expected: {
      subtotal_cents: 1000,
      discount_cents: 1000,
      tax_cents: 0,
      total_cents: 0,
      lines: [out(700, 700, 0, 0), out(300, 300, 0, 0)],
    },
  },
  {
    name: "above the subtotal is capped at the subtotal",
    lines: [line(2, 500, "standard"), line(1, 250, "reduced")],
    discount: { type: "fixed", amount_cents: 5000 },
    rates: DE,
    taxExempt: false,
    expected: {
      subtotal_cents: 1250,
      discount_cents: 1250,
      tax_cents: 0,
      total_cents: 0,
      lines: [out(1000, 1000, 0, 0), out(250, 250, 0, 0)],
    },
  },
];

const ZERO_AND_EXEMPT: Case[] = [
  {
    name: "zero subtotal with a fixed discount",
    lines: [line(3, 0, "standard"), line(1, 0, "reduced")],
    discount: { type: "fixed", amount_cents: 500 },
    rates: DE,
    taxExempt: false,
    expected: {
      subtotal_cents: 0,
      discount_cents: 0,
      tax_cents: 0,
      total_cents: 0,
      lines: [out(0, 0, 0, 0), out(0, 0, 0, 0)],
    },
  },
  {
    name: "zero subtotal with a percent discount",
    lines: [line(1, 0, "standard"), line(2, 0, "exempt")],
    discount: { type: "percent", basis_points: 1500 },
    rates: CA,
    taxExempt: false,
    expected: {
      subtotal_cents: 0,
      discount_cents: 0,
      tax_cents: 0,
      total_cents: 0,
      lines: [out(0, 0, 0, 0), out(0, 0, 0, 0)],
    },
  },
  {
    name: "no lines at all",
    lines: [],
    discount: { type: "fixed", amount_cents: 500 },
    rates: DE,
    taxExempt: false,
    expected: { subtotal_cents: 0, discount_cents: 0, tax_cents: 0, total_cents: 0, lines: [] },
  },
  {
    name: "tax-exempt customer, fixed discount, each tax code",
    lines: [line(1, 10000, "standard"), line(3, 333, "reduced"), line(1, 1, "exempt")],
    discount: { type: "fixed", amount_cents: 2500 },
    rates: DE,
    taxExempt: true,
    expected: {
      subtotal_cents: 11000,
      discount_cents: 2500,
      tax_cents: 0,
      total_cents: 8500,
      lines: [out(10000, 2272, 7728, 0), out(999, 227, 772, 0), out(1, 1, 0, 0)],
    },
  },
  {
    name: "tax-exempt customer, percent discount",
    lines: [line(1, 9999, "standard"), line(4, 125, "reduced")],
    discount: { type: "percent", basis_points: 1250 },
    rates: FR,
    taxExempt: true,
    expected: {
      subtotal_cents: 10499,
      discount_cents: 1312,
      tax_cents: 0,
      total_cents: 9187,
      lines: [out(9999, 1249, 8750, 0), out(500, 63, 437, 0)],
    },
  },
  {
    name: "tax-exempt customer, no discount",
    lines: [line(2, 4999, "standard"), line(1, 1, "reduced")],
    discount: { type: "none" },
    rates: CA,
    taxExempt: true,
    expected: {
      subtotal_cents: 9999,
      discount_cents: 0,
      tax_cents: 0,
      total_cents: 9999,
      lines: [out(9998, 0, 9998, 0), out(1, 0, 1, 0)],
    },
  },
];

function expectUnchanged(cases: Case[]) {
  for (const c of cases) {
    const result = computeTotals(structuredClone(c.lines), structuredClone(c.discount), { ...c.rates }, c.taxExempt);
    expect(result, `shared/totals: ${c.name}`).toEqual(c.expected);
  }
}

describe("computeTotals from shared/totals", () => {
  // checks: "Behavior must not change: `computeTotals` returns exactly what it returns today for every input."
  it("no discount: several lines with each tax code, tax rounded half up per line", () => {
    expectUnchanged(NO_DISCOUNT);
  });

  // checks: "Behavior must not change: `computeTotals` returns exactly what it returns today for every input."
  it("percent discount: rounded half up, spread across lines, last line takes the remainder", () => {
    expectUnchanged(PERCENT);
  });

  // checks: "Behavior must not change: `computeTotals` returns exactly what it returns today for every input."
  it("fixed discount below, equal to, and above the subtotal, spread across lines", () => {
    expectUnchanged(FIXED);
  });

  // checks: "Behavior must not change: `computeTotals` returns exactly what it returns today for every input."
  it("zero subtotal, no lines, and tax-exempt customers", () => {
    expectUnchanged(ZERO_AND_EXEMPT);
  });

  // checks: "Then make `server/lib/totals.ts` and `web/src/lib/totals.ts` re-export everything from `shared/totals.ts` instead of containing their own code, so every existing import keeps working."
  it("server/lib/totals and web/src/lib/totals export the shared computeTotals itself", () => {
    expect(serverComputeTotals).toBe(computeTotals);
    expect(webComputeTotals).toBe(computeTotals);
  });
});
