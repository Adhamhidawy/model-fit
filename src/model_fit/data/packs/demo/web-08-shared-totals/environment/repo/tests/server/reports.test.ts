import { makeCustomer, makeInvoice, setup } from "./helpers";

describe("reports", () => {
  it("buckets open balances by days past due", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { region: "US-OR", terms_days: 30 });
    const a = await makeInvoice(api, c.id, { issue_date: "2026-01-01" }); // due 2026-01-31
    const b = await makeInvoice(api, c.id, { issue_date: "2026-03-01" }); // due 2026-03-31
    await api.post(`/api/invoices/${a.id}/send`).expect(200);
    await api.post(`/api/invoices/${b.id}/send`).expect(200);
    const res = await api.get("/api/reports/aging?as_of=2026-03-15").expect(200);
    const byLabel = Object.fromEntries(res.body.buckets.map((x: { label: string; balance_cents: number }) => [x.label, x.balance_cents]));
    expect(byLabel["current"]).toBe(20_000);
    expect(byLabel["31-60"]).toBe(20_000); // 43 days late
  });

  it("totals payments by month", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { region: "US-OR" });
    const inv = await makeInvoice(api, c.id);
    await api.post(`/api/invoices/${inv.id}/send`).expect(200);
    await api.post(`/api/invoices/${inv.id}/payments`).send({ amount_cents: 7_000, paid_on: "2026-04-02" }).expect(201);
    const res = await api.get("/api/reports/revenue?year=2026").expect(200);
    expect(res.body.months).toHaveLength(12);
    expect(res.body.months[3]).toEqual({ month: "2026-04", received_cents: 7_000 });
  });

  it("exports invoices as CSV", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { name: "Wonka", region: "US-OR" });
    await makeInvoice(api, c.id, { notes: "net 30" });
    const res = await api.get("/api/reports/invoices.csv").expect(200);
    expect(res.headers["content-type"]).toMatch(/text\/csv/);
    expect(res.text.split("\r\n")[0]).toBe("number,status,customer,issue_date,due_date,total_cents,balance_cents,notes");
  });
});
