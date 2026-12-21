import { makeCustomer, makeInvoice, setup } from "./helpers";

async function sentInvoice() {
  const ctx = setup();
  const c = await makeCustomer(ctx.api, { region: "US-OR" }); // no sales tax: total 200.00
  const inv = await makeInvoice(ctx.api, c.id);
  await ctx.api.post(`/api/invoices/${inv.id}/send`).expect(200);
  return { ...ctx, id: inv.id as number };
}

describe("payments API", () => {
  it("moves through partially paid to paid", async () => {
    const { api, id } = await sentInvoice();
    let res = await api.post(`/api/invoices/${id}/payments`).send({ amount_cents: 5_000, paid_on: "2026-03-05" }).expect(201);
    expect(res.body.status).toBe("partially_paid");
    expect(res.body.balance_cents).toBe(15_000);
    res = await api.post(`/api/invoices/${id}/payments`).send({ amount_cents: 15_000, paid_on: "2026-03-20" }).expect(201);
    expect(res.body.status).toBe("paid");
    expect(res.body.balance_cents).toBe(0);
  });

  it("refuses payments on drafts", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    const inv = await makeInvoice(api, c.id);
    await api.post(`/api/invoices/${inv.id}/payments`).send({ amount_cents: 100, paid_on: "2026-03-05" }).expect(409);
  });

  it("cannot void an invoice with payments", async () => {
    const { api, id } = await sentInvoice();
    await api.post(`/api/invoices/${id}/payments`).send({ amount_cents: 1_000, paid_on: "2026-03-05" }).expect(201);
    await api.post(`/api/invoices/${id}/void`).expect(409);
  });
});
