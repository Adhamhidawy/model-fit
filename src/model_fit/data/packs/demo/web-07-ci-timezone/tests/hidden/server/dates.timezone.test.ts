// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { addDays, dueDate, todayUtc } from "../../../server/lib/dates";

// A due date is the issue date plus the customer's terms (15, 30 or 60 days), counted on the
// calendar in UTC (README). Every expected value below was worked out by hand on the calendar,
// so it must come out the same whatever TZ the process runs in.
//
// 2026 clock changes these cases cross:
//   spring forward: US 8 Mar, EU 29 Mar, NZ 27 Sep
//   fall back:      NZ 5 Apr, EU 25 Oct, US 1 Nov

type Case = [issue: string, terms: 15 | 30 | 60, due: string];

function expectDueDates(cases: Case[]) {
  const viaDueDate = cases.map(([issue, terms]) => [issue, terms, dueDate(issue, terms)]);
  expect(viaDueDate).toEqual(cases);
  const viaAddDays = cases.map(([issue, terms]) => [issue, terms, addDays(issue, terms)]);
  expect(viaAddDays).toEqual(cases);
}

describe("date helpers keep UTC calendar dates in any timezone", () => {
  // checks: "expected '2026-03-15' to be '2026-03-16'"
  it("gives 2026-03-16 for the failing CI case (issued 2026-03-01 on 15-day terms), and the 30/60-day equivalents", () => {
    expectDueDates([
      ["2026-03-01", 15, "2026-03-16"],
      ["2026-03-01", 30, "2026-03-31"],
      ["2026-03-01", 60, "2026-04-30"],
    ]);
  });

  // checks: "Dates in this app are calendar dates in UTC (see the README)."
  it("handles month ends, Feb 28/29 and year ends for 15, 30 and 60 day terms", () => {
    expectDueDates([
      // month ends and a short February (2026 is not a leap year)
      ["2026-01-31", 15, "2026-02-15"],
      ["2026-01-29", 30, "2026-02-28"],
      ["2026-01-30", 30, "2026-03-01"],
      ["2026-01-31", 30, "2026-03-02"],
      ["2026-01-31", 60, "2026-04-01"],
      ["2026-02-13", 15, "2026-02-28"],
      ["2026-02-14", 15, "2026-03-01"],
      ["2026-04-30", 30, "2026-05-30"],
      ["2026-05-31", 30, "2026-06-30"],
      ["2026-06-30", 60, "2026-08-29"],
      // leap year 2028
      ["2028-02-14", 15, "2028-02-29"],
      ["2028-01-30", 30, "2028-02-29"],
      ["2028-02-29", 15, "2028-03-15"],
      ["2028-02-29", 60, "2028-04-29"],
      // year ends
      ["2026-12-16", 15, "2026-12-31"],
      ["2026-12-17", 15, "2027-01-01"],
      ["2026-12-02", 30, "2027-01-01"],
      ["2026-12-31", 30, "2027-01-30"],
      ["2026-11-02", 60, "2027-01-01"],
      ["2026-12-31", 60, "2027-03-01"],
      ["2027-12-31", 60, "2028-02-29"],
    ]);
  });

  // checks: "Fix the code so that the test suite passes in every timezone, not only UTC and Berlin."
  it("does not lose a day when the terms cross a spring-forward clock change (US 8 Mar, EU 29 Mar, NZ 27 Sep 2026)", () => {
    expectDueDates([
      // US, 8 March
      ["2026-02-25", 15, "2026-03-12"],
      ["2026-02-21", 15, "2026-03-08"],
      ["2026-03-08", 15, "2026-03-23"],
      ["2026-02-20", 30, "2026-03-22"],
      ["2026-01-20", 60, "2026-03-21"],
      // EU, 29 March
      ["2026-03-20", 15, "2026-04-04"],
      ["2026-03-05", 30, "2026-04-04"],
      ["2026-02-27", 30, "2026-03-29"],
      ["2026-03-29", 30, "2026-04-28"],
      ["2026-02-01", 60, "2026-04-02"],
      // New Zealand, 27 September
      ["2026-09-20", 15, "2026-10-05"],
      ["2026-09-27", 15, "2026-10-12"],
      ["2026-09-15", 30, "2026-10-15"],
      ["2026-08-15", 60, "2026-10-14"],
      ["2026-07-29", 60, "2026-09-27"],
    ]);
  });

  // checks: "Fix the code so that the test suite passes in every timezone, not only UTC and Berlin."
  it("does not gain or lose a day when the terms cross a fall-back clock change (NZ 5 Apr, EU 25 Oct, US 1 Nov 2026)", () => {
    expectDueDates([
      // New Zealand, 5 April
      ["2026-03-30", 15, "2026-04-14"],
      ["2026-03-21", 15, "2026-04-05"],
      ["2026-03-30", 30, "2026-04-29"],
      ["2026-04-05", 30, "2026-05-05"],
      ["2026-03-30", 60, "2026-05-29"],
      ["2026-02-04", 60, "2026-04-05"],
      // EU, 25 October
      ["2026-10-20", 15, "2026-11-04"],
      ["2026-10-10", 15, "2026-10-25"],
      ["2026-10-01", 30, "2026-10-31"],
      ["2026-10-25", 30, "2026-11-24"],
      ["2026-09-01", 60, "2026-10-31"],
      // US, 1 November
      ["2026-10-26", 15, "2026-11-10"],
      ["2026-11-01", 15, "2026-11-16"],
      ["2026-10-02", 30, "2026-11-01"],
      ["2026-10-26", 30, "2026-11-25"],
      ["2026-10-26", 60, "2026-12-25"],
    ]);
  });

  // checks: "Dates in this app are calendar dates in UTC (see the README)."
  it("todayUtc returns the UTC calendar date near midnight, not the local one", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      // Local date is already 2 March east of UTC (Berlin, Tokyo, Auckland).
      vi.setSystemTime(new Date("2026-03-01T23:30:00Z"));
      expect(todayUtc()).toBe("2026-03-01");
      // Local date is still 28 February west of UTC (Los Angeles, Honolulu).
      vi.setSystemTime(new Date("2026-03-01T00:30:00Z"));
      expect(todayUtc()).toBe("2026-03-01");
      vi.setSystemTime(new Date("2026-12-31T23:59:59Z"));
      expect(todayUtc()).toBe("2026-12-31");
      vi.setSystemTime(new Date("2027-01-01T00:00:00Z"));
      expect(todayUtc()).toBe("2027-01-01");
    } finally {
      vi.useRealTimers();
    }
  });
});
