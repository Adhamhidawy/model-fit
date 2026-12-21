import { makeCustomer, makeInvoice, setup } from "./helpers";

describe("invoices API", () => {
  it("creates a draft with totals and a due date from the customer's terms", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { region: "US-CA", terms_days: 15 });
    const inv = await makeInvoice(api, c.id);
    expect(inv.status).toBe("draft");
    expect(inv.number).toBeNull();
    expect(inv.due_date).toBe("2026-03-16");
    expect(inv.totals.subtotal_cents).toBe(20_000);
    expect(inv.totals.tax_cents).toBe(1450); // 7.25% of 200.00
    expect(inv.totals.total_cents).toBe(21_450);
    expect(inv.balance_cents).toBe(21_450);
  });

  it("assigns a number when sent", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    const a = await makeInvoice(api, c.id);
    const b = await makeInvoice(api, c.id);
    expect((await api.post(`/api/invoices/${a.id}/send`).expect(200)).body.number).toBe("INV-2026-0001");
    expect((await api.post(`/api/invoices/${b.id}/send`).expect(200)).body.number).toBe("INV-2026-0002");
  });

  it("only edits drafts", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    const inv = await makeInvoice(api, c.id);
    await api.patch(`/api/invoices/${inv.id}`).send({ notes: "PO 1234" }).expect(200);
    await api.post(`/api/invoices/${inv.id}/send`).expect(200);
    await api.patch(`/api/invoices/${inv.id}`).send({ notes: "late change" }).expect(409);
  });

  it("rejects invalid input", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    await api.post("/api/invoices").send({ customer_id: c.id, issue_date: "2026-02-30", lines: [] }).expect(400);
  });

  it("lists invoices newest first with paging", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    for (const d of ["2026-01-10", "2026-02-10", "2026-03-10"]) await makeInvoice(api, c.id, { issue_date: d });
    const res = await api.get("/api/invoices?pageSize=2").expect(200);
    expect(res.body.total).toBe(3);
    expect(res.body.items.map((i: { issue_date: string }) => i.issue_date)).toEqual(["2026-03-10", "2026-02-10"]);
  });
});
