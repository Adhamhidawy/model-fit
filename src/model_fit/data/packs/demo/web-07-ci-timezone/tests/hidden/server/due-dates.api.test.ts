// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { makeCustomer, makeInvoice, setup } from "../helpers";

// Due dates through the API: issue date + the customer's terms, as calendar dates in UTC.
// Expected values were worked out by hand and must not depend on the process timezone.
// 2026 clock changes: spring forward US 8 Mar, EU 29 Mar, NZ 27 Sep; fall back NZ 5 Apr, EU 25 Oct, US 1 Nov.

type Terms = 15 | 30 | 60;
type Case = [terms: Terms, issue: string, due: string];

const CASES: Case[] = [
  [15, "2026-03-20", "2026-04-04"], // crosses EU spring forward
  [15, "2026-10-26", "2026-11-10"], // crosses US fall back
  [15, "2026-02-13", "2026-02-28"], // lands on Feb 28
  [15, "2026-12-17", "2027-01-01"], // crosses the year end
  [30, "2026-02-20", "2026-03-22"], // crosses US spring forward
  [30, "2026-03-30", "2026-04-29"], // crosses NZ fall back
  [30, "2026-01-31", "2026-03-02"], // month end through a short February
  [30, "2028-01-30", "2028-02-29"], // lands on a leap day
  [60, "2026-08-15", "2026-10-14"], // crosses NZ spring forward
  [60, "2026-10-01", "2026-11-30"], // crosses EU and US fall back
  [60, "2027-12-31", "2028-02-29"], // year end into a leap day
];

type Api = ReturnType<typeof setup>["api"];

async function customersByTerms(api: Api): Promise<Record<Terms, number>> {
  const ids = {} as Record<Terms, number>;
  for (const terms of [15, 30, 60] as const) {
    ids[terms] = (await makeCustomer(api, { region: "US-OR", terms_days: terms })).id;
  }
  return ids;
}

async function bucketsAt(api: Api, asOf: string): Promise<Record<string, number>> {
  const res = await api.get(`/api/reports/aging?as_of=${asOf}`).expect(200);
  return Object.fromEntries(
    res.body.buckets.map((b: { label: string; balance_cents: number }) => [b.label, b.balance_cents]),
  );
}

describe("due dates through the API in any timezone", () => {
  // checks: "Dates in this app are calendar dates in UTC (see the README)."
  it("returns the UTC calendar due date for 15, 30 and 60 day customers on create, get and list", async () => {
    const { api } = setup();
    const customer = await customersByTerms(api);

    const created: { id: number; row: Case }[] = [];
    for (const [terms, issue] of CASES) {
      const inv = await makeInvoice(api, customer[terms], { issue_date: issue });
      created.push({ id: inv.id, row: [terms, inv.issue_date, inv.due_date] });
    }
    expect(created.map((c) => c.row)).toEqual(CASES);

    const fetched: Case[] = [];
    for (const { id, row } of created) {
      const inv = (await api.get(`/api/invoices/${id}`).expect(200)).body;
      fetched.push([row[0], inv.issue_date, inv.due_date]);
    }
    expect(fetched).toEqual(CASES);

    const list = await api.get("/api/invoices?pageSize=100").expect(200);
    const listed = new Map<number, string>(
      list.body.items.map((i: { id: number; due_date: string }) => [i.id, i.due_date]),
    );
    expect(created.map(({ id, row }) => [row[0], row[1], listed.get(id)])).toEqual(CASES);
  });

  // checks: "Fix the code so that the test suite passes in every timezone, not only UTC and Berlin."
  it("recomputes the due date in UTC when a draft's issue date is edited", async () => {
    const { api } = setup();
    const customer = await customersByTerms(api);

    const a = await makeInvoice(api, customer[60], { issue_date: "2026-01-05" });
    expect(a.due_date).toBe("2026-03-06");
    const edits60: [string, string][] = [
      ["2026-09-01", "2026-10-31"], // crosses NZ spring forward and EU fall back
      ["2026-11-02", "2027-01-01"], // year end
      ["2028-01-01", "2028-03-01"], // through a leap February
    ];
    for (const [issue, due] of edits60) {
      const res = await api.patch(`/api/invoices/${a.id}`).send({ issue_date: issue }).expect(200);
      expect([issue, res.body.due_date]).toEqual([issue, due]);
      expect((await api.get(`/api/invoices/${a.id}`).expect(200)).body.due_date).toBe(due);
    }

    const b = await makeInvoice(api, customer[15], { issue_date: "2026-03-01" });
    expect(b.due_date).toBe("2026-03-16");
    const edits15: [string, string][] = [
      ["2026-03-25", "2026-04-09"], // crosses EU spring forward and NZ fall back
      ["2026-10-17", "2026-11-01"], // crosses EU fall back, lands on US fall back
    ];
    for (const [issue, due] of edits15) {
      const res = await api.patch(`/api/invoices/${b.id}`).send({ issue_date: issue }).expect(200);
      expect([issue, res.body.due_date]).toEqual([issue, due]);
    }
  });

  // checks: "Dates in this app are calendar dates in UTC (see the README)."
  it("ages open balances by whole UTC calendar days past the due date, across clock changes", async () => {
    const { api } = setup();
    const customer = await customersByTerms(api);
    // 15-day terms: issued 2026-02-20, due 2026-03-07. Total 200.00 (US-OR has no sales tax).
    const a = await makeInvoice(api, customer[15], { issue_date: "2026-02-20" });
    // 60-day terms: issued 2026-08-15, due 2026-10-14. Total 50.00.
    const b = await makeInvoice(api, customer[60], {
      issue_date: "2026-08-15",
      lines: [{ description: "Retainer", quantity: 1, unit_price_cents: 5_000 }],
    });
    expect([a.due_date, b.due_date]).toEqual(["2026-03-07", "2026-10-14"]);
    await api.post(`/api/invoices/${a.id}/send`).expect(200);
    await api.post(`/api/invoices/${b.id}/send`).expect(200);

    const expected: [string, Record<string, number>][] = [
      ["2026-03-07", { current: 20_000, "1-30": 0, "31-60": 0, "61-90": 0, "90+": 0 }], // A due today
      ["2026-03-08", { current: 0, "1-30": 20_000, "31-60": 0, "61-90": 0, "90+": 0 }], // A 1 day late
      ["2026-04-06", { current: 0, "1-30": 20_000, "31-60": 0, "61-90": 0, "90+": 0 }], // A 30 days late
      ["2026-04-07", { current: 0, "1-30": 0, "31-60": 20_000, "61-90": 0, "90+": 0 }], // A 31 days late
      ["2026-10-14", { current: 5_000, "1-30": 0, "31-60": 0, "61-90": 0, "90+": 20_000 }], // B due today
      ["2026-10-15", { current: 0, "1-30": 5_000, "31-60": 0, "61-90": 0, "90+": 20_000 }], // B 1 day late
      ["2026-11-13", { current: 0, "1-30": 5_000, "31-60": 0, "61-90": 0, "90+": 20_000 }], // B 30 days late
      ["2026-11-14", { current: 0, "1-30": 0, "31-60": 5_000, "61-90": 0, "90+": 20_000 }], // B 31 days late
    ];
    const actual: [string, Record<string, number>][] = [];
    for (const [asOf] of expected) actual.push([asOf, await bucketsAt(api, asOf)]);
    expect(actual).toEqual(expected);
  });
});
