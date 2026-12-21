// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { makeCustomer, makeInvoice, setup } from "../helpers";

// A sent invoice for a taxed customer, so the total carries tax and odd cents.
// The total is read back from the API rather than computed here.
async function sentTaxedInvoice() {
  const ctx = setup();
  const c = await makeCustomer(ctx.api, { region: "US-CA" });
  const inv = await makeInvoice(ctx.api, c.id, {
    issue_date: "2026-03-01",
    lines: [{ description: "Consulting", quantity: 3, unit_price_cents: 33_333 }],
  });
  const sent = await ctx.api.post(`/api/invoices/${inv.id}/send`).expect(200);
  const total = sent.body.totals.total_cents as number;
  expect(sent.body.balance_cents).toBe(total);
  expect(total).toBeGreaterThan(10_000);
  return { ...ctx, id: inv.id as number, customerId: c.id, total };
}

function pay(api: ReturnType<typeof setup>["api"], id: number, amount_cents: number, paid_on: string) {
  return api.post(`/api/invoices/${id}/payments`).send({ amount_cents, paid_on, method: "bank_transfer" });
}

function expectSuccess(res: { status: number }) {
  expect(res.status).toBeGreaterThanOrEqual(200);
  expect(res.status).toBeLessThan(300);
}

describe("payment status after recording payments", () => {
  // checks: "when a recorded payment brings the open balance to exactly zero, the invoice status becomes `paid`."
  it("marks the invoice paid when one bank transfer pays it in full", async () => {
    const { api, id, customerId, total } = await sentTaxedInvoice();

    const res = await pay(api, id, total, "2026-03-10");
    expectSuccess(res);
    expect(res.body.balance_cents).toBe(0);
    expect(res.body.paid_cents).toBe(total);
    expect(res.body.status).toBe("paid");

    const get = await api.get(`/api/invoices/${id}`).expect(200);
    expect(get.body.status).toBe("paid");
    expect(get.body.balance_cents).toBe(0);

    const list = await api.get(`/api/invoices?status=paid&customerId=${customerId}`).expect(200);
    expect(list.body.items.map((i: { id: number }) => i.id)).toContain(id);
  });

  // checks: "The same happens when the last of several payments clears the balance."
  it("marks the invoice paid when the last of several payments (one cent) clears the balance", async () => {
    const { api, id, total } = await sentTaxedInvoice();

    let res = await pay(api, id, 1_000, "2026-03-05");
    expectSuccess(res);
    expect(res.body.status).toBe("partially_paid");

    res = await pay(api, id, total - 1_000 - 1, "2026-03-12");
    expectSuccess(res);
    expect(res.body.balance_cents).toBe(1);
    expect(res.body.status).toBe("partially_paid");

    res = await pay(api, id, 1, "2026-03-20");
    expectSuccess(res);
    expect(res.body.balance_cents).toBe(0);
    expect(res.body.payments).toHaveLength(3);
    expect(res.body.status).toBe("paid");

    const get = await api.get(`/api/invoices/${id}`).expect(200);
    expect(get.body.status).toBe("paid");
  });

  // checks: "While any balance remains after a payment, the status is `partially_paid`."
  it("stays partially_paid when a payment leaves a balance, even a single cent", async () => {
    const { api, id, total } = await sentTaxedInvoice();

    let res = await pay(api, id, 2_500, "2026-03-05");
    expectSuccess(res);
    expect(res.body.status).toBe("partially_paid");
    expect(res.body.balance_cents).toBe(total - 2_500);

    res = await pay(api, id, total - 2_500 - 1, "2026-03-06");
    expectSuccess(res);
    expect(res.body.balance_cents).toBe(1);
    expect(res.body.status).toBe("partially_paid");

    const get = await api.get(`/api/invoices/${id}`).expect(200);
    expect(get.body.status).toBe("partially_paid");
    expect(get.body.balance_cents).toBe(1);
  });

  // checks: "Once an invoice is `paid`, recording another payment on it is refused with HTTP 409."
  it("refuses another payment on an invoice paid in full with 409 and leaves it unchanged", async () => {
    const { api, id, total } = await sentTaxedInvoice();
    const first = await pay(api, id, total, "2026-03-10");
    expectSuccess(first);

    await pay(api, id, 1, "2026-03-11").expect(409);

    const get = await api.get(`/api/invoices/${id}`).expect(200);
    expect(get.body.status).toBe("paid");
    expect(get.body.payments).toHaveLength(1);
    expect(get.body.paid_cents).toBe(total);
    expect(get.body.balance_cents).toBe(0);
  });

  // checks: "Once an invoice is `paid`, recording another payment on it is refused with HTTP 409."
  it("refuses any further payment with 409 after several payments paid the invoice off", async () => {
    const { api, id, total } = await sentTaxedInvoice();
    expectSuccess(await pay(api, id, 4_000, "2026-03-05"));
    expectSuccess(await pay(api, id, total - 4_000, "2026-03-15"));

    await pay(api, id, 500, "2026-03-16").expect(409);
    await pay(api, id, 1, "2026-03-17").expect(409);

    const get = await api.get(`/api/invoices/${id}`).expect(200);
    expect(get.body.status).toBe("paid");
    expect(get.body.payments).toHaveLength(2);
  });

  // checks: "Payments are recorded with `POST /api/invoices/:id/payments`; the response is the updated invoice."
  it("returns the updated invoice from the payments endpoint", async () => {
    const { api, id, total } = await sentTaxedInvoice();

    const partial = await pay(api, id, 3_000, "2026-03-05");
    expectSuccess(partial);
    let get = await api.get(`/api/invoices/${id}`).expect(200);
    expect(partial.body).toEqual(get.body);
    expect(partial.body.id).toBe(id);
    expect(partial.body.payments).toHaveLength(1);

    const final = await pay(api, id, total - 3_000, "2026-03-09");
    expectSuccess(final);
    get = await api.get(`/api/invoices/${id}`).expect(200);
    expect(final.body).toEqual(get.body);
    expect(final.body.payments).toHaveLength(2);
  });
});
