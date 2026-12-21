// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { makeCustomer, makeInvoice, setup } from "../helpers";

type Api = ReturnType<typeof setup>["api"];
type Item = { id: number; customer_id: number; customer_name: string; status: string; issue_date: string };
type ListBody = { items: Item[]; page: number; pageSize: number; total: number };

async function list(api: Api, params: Record<string, string | number>): Promise<ListBody> {
  const query = Object.entries(params)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
    .join("&");
  const res = await api.get(`/api/invoices?${query}`).expect(200);
  return res.body as ListBody;
}

const ids = (body: ListBody) => body.items.map((i) => i.id).sort((a, b) => a - b);
const sorted = (xs: number[]) => [...xs].sort((a, b) => a - b);

describe("GET /api/invoices?q= (customer name search)", () => {
  // checks: "When `q` is non-empty, only invoices whose customer's name contains `q` are returned, ignoring upper/lower case."
  it("returns only invoices whose customer name contains q, ignoring case", async () => {
    const { api } = setup();
    const globex = await makeCustomer(api, { name: "Globex Corp" });
    const initech = await makeCustomer(api, { name: "Initech" });
    const umbrella = await makeCustomer(api, { name: "Umbrella globex Ltd" });
    const g1 = await makeInvoice(api, globex.id);
    const g2 = await makeInvoice(api, globex.id, { issue_date: "2026-03-05" });
    await makeInvoice(api, initech.id);
    const u1 = await makeInvoice(api, umbrella.id);

    const mixed = await list(api, { q: "gLoBeX" });
    expect(mixed.total).toBe(3);
    expect(ids(mixed)).toEqual(sorted([g1.id, g2.id, u1.id]));
    for (const item of mixed.items) expect(item.customer_name.toLowerCase()).toContain("globex");

    const upper = await list(api, { q: "GLOBEX CORP" });
    expect(upper.total).toBe(2);
    expect(ids(upper)).toEqual(sorted([g1.id, g2.id]));

    const none = await list(api, { q: "nosuchcustomer" });
    expect(none.total).toBe(0);
    expect(none.items).toEqual([]);

    // An empty q is not a filter: every invoice comes back.
    const empty = await list(api, { q: "" });
    expect(empty.total).toBe(4);
  });

  // checks: "`total` counts only the matching invoices."
  it("counts only matching invoices in total and pages through the matches", async () => {
    const { api } = setup();
    const globex = await makeCustomer(api, { name: "Globex Corp" });
    const initech = await makeCustomer(api, { name: "Initech" });
    const matching: number[] = [];
    for (const d of ["2026-01-10", "2026-02-10", "2026-03-10"]) {
      matching.push((await makeInvoice(api, globex.id, { issue_date: d })).id);
    }
    for (const d of ["2026-01-11", "2026-01-12", "2026-02-11", "2026-03-11", "2026-03-12"]) {
      await makeInvoice(api, initech.id, { issue_date: d });
    }

    const first = await list(api, { q: "globex", pageSize: 2, page: 1 });
    const second = await list(api, { q: "globex", pageSize: 2, page: 2 });
    expect(first.total).toBe(3);
    expect(second.total).toBe(3);
    expect(first.items).toHaveLength(2);
    expect(second.items).toHaveLength(1);
    expect(sorted([...ids(first), ...ids(second)])).toEqual(sorted(matching));
  });

  // checks: "`q` is matched literally: a `%` or `_` in it matches only that character."
  it("matches % in q only as a literal percent sign", async () => {
    const { api } = setup();
    const organic = await makeCustomer(api, { name: "100% Organic" });
    const islands = await makeCustomer(api, { name: "1000 Islands" });
    const plain = await makeCustomer(api, { name: "Plain Foods" });
    const o1 = await makeInvoice(api, organic.id);
    await makeInvoice(api, islands.id);
    await makeInvoice(api, plain.id);

    const percent = await list(api, { q: "%" });
    expect(percent.total).toBe(1);
    expect(ids(percent)).toEqual([o1.id]);

    const zeroPercent = await list(api, { q: "0%" });
    expect(zeroPercent.total).toBe(1);
    expect(ids(zeroPercent)).toEqual([o1.id]);

    const withCase = await list(api, { q: "0% ORG" });
    expect(ids(withCase)).toEqual([o1.id]);
  });

  // checks: "`q` is matched literally: a `%` or `_` in it matches only that character."
  it("matches _ in q only as a literal underscore", async () => {
    const { api } = setup();
    const under = await makeCustomer(api, { name: "foo_bar Ltd" });
    const lookalike = await makeCustomer(api, { name: "fooXbar Inc" });
    const plain = await makeCustomer(api, { name: "Zed" });
    const f1 = await makeInvoice(api, under.id);
    await makeInvoice(api, lookalike.id);
    await makeInvoice(api, plain.id);

    const underscore = await list(api, { q: "_" });
    expect(underscore.total).toBe(1);
    expect(ids(underscore)).toEqual([f1.id]);

    const inner = await list(api, { q: "o_b" });
    expect(inner.total).toBe(1);
    expect(ids(inner)).toEqual([f1.id]);

    const upper = await list(api, { q: "FOO_B" });
    expect(upper.total).toBe(1);
    expect(ids(upper)).toEqual([f1.id]);
  });

  // checks: "It combines with the existing filters (`status`, `customerId`, `from`, `to`), and `total` counts only the matching invoices."
  it("combines q with status, customerId, from and to", async () => {
    const { api } = setup();
    const globex = await makeCustomer(api, { name: "Globex Corp" });
    const globexWest = await makeCustomer(api, { name: "Globex West" });
    const initech = await makeCustomer(api, { name: "Initech" });

    const gJan = await makeInvoice(api, globex.id, { issue_date: "2026-01-15" });
    const gFeb = await makeInvoice(api, globex.id, { issue_date: "2026-02-15" });
    const gMar = await makeInvoice(api, globex.id, { issue_date: "2026-03-15" });
    const wFeb = await makeInvoice(api, globexWest.id, { issue_date: "2026-02-20" });
    const iFeb = await makeInvoice(api, initech.id, { issue_date: "2026-02-15" });
    for (const inv of [gJan, gMar, wFeb, iFeb]) await api.post(`/api/invoices/${inv.id}/send`).expect(200);
    // gFeb stays a draft.

    const sent = await list(api, { q: "globex", status: "sent" });
    expect(sent.total).toBe(3);
    expect(ids(sent)).toEqual(sorted([gJan.id, gMar.id, wFeb.id]));
    for (const item of sent.items) expect(item.status).toBe("sent");

    const drafts = await list(api, { q: "GLOBEX", status: "draft" });
    expect(drafts.total).toBe(1);
    expect(ids(drafts)).toEqual([gFeb.id]);

    const byCustomer = await list(api, { q: "globex", customerId: globexWest.id });
    expect(byCustomer.total).toBe(1);
    expect(ids(byCustomer)).toEqual([wFeb.id]);

    const wrongCustomer = await list(api, { q: "globex", customerId: initech.id });
    expect(wrongCustomer.total).toBe(0);
    expect(wrongCustomer.items).toEqual([]);

    const february = await list(api, { q: "globex", from: "2026-02-01", to: "2026-02-28" });
    expect(february.total).toBe(2);
    expect(ids(february)).toEqual(sorted([gFeb.id, wFeb.id]));

    const all = await list(api, { q: "globex", status: "sent", from: "2026-02-01", to: "2026-03-31" });
    expect(all.total).toBe(2);
    expect(ids(all)).toEqual(sorted([gMar.id, wFeb.id]));
  });
});
