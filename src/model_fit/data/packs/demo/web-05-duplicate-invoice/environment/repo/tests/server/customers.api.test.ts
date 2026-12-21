import { makeCustomer, setup } from "./helpers";

describe("customers API", () => {
  it("searches by name or email, case-insensitively", async () => {
    const { api } = setup();
    await makeCustomer(api, { name: "Globex Corp", email: "ap@globex.test" });
    await makeCustomer(api, { name: "Initech", email: "billing@initech.test" });
    const byName = await api.get("/api/customers?q=GLOBEX").expect(200);
    expect(byName.body.items.map((c: { name: string }) => c.name)).toEqual(["Globex Corp"]);
    const byEmail = await api.get("/api/customers?q=initech.test").expect(200);
    expect(byEmail.body.total).toBe(1);
  });

  it("rejects a duplicate email", async () => {
    const { api } = setup();
    await makeCustomer(api, { email: "dup@example.test" });
    await api.post("/api/customers").send({ name: "Other", email: "DUP@example.test", region: "US-NY" }).expect(409);
  });

  it("returns 404 for an unknown customer", async () => {
    const { api } = setup();
    await api.get("/api/customers/999").expect(404);
  });
});
