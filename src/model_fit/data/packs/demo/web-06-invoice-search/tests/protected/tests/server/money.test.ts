import { applyBasisPoints, formatCents, parseAmount, sum } from "../../server/lib/money";

describe("money", () => {
  it("applies basis points with half-up rounding", () => {
    expect(applyBasisPoints(1000, 825)).toBe(83); // 82.5 -> 83
    expect(applyBasisPoints(999, 1000)).toBe(100); // 99.9 -> 100
  });

  it("sums cents", () => {
    expect(sum([100, 250, 1])).toBe(351);
  });

  it("formats dollars", () => {
    expect(formatCents(123456)).toBe("$1,234.56");
    expect(formatCents(-5)).toBe("-$0.05");
  });

  it("parses amounts", () => {
    expect(parseAmount("12.3")).toBe(1230);
    expect(parseAmount("7")).toBe(700);
    expect(() => parseAmount("1.234")).toThrow();
  });
});
