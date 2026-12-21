// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { InvoiceList } from "../../../web/src/components/InvoiceList";

type Filter = { status?: string; page?: number; q?: string };

const row = (id: number, status = "sent") => ({
  id,
  number: `INV-2026-${String(id).padStart(4, "0")}`,
  status,
  customer_id: 1,
  customer_name: "Acme",
  issue_date: "2026-03-01",
  due_date: "2026-03-31",
  total_cents: 10_000,
  balance_cents: 10_000,
});

function makeLoad(total = 2) {
  return vi.fn((filter: Filter) => {
    void filter;
    return Promise.resolve({ items: [row(1), row(2)], page: 1, pageSize: 20, total });
  });
}

type Load = ReturnType<typeof makeLoad>;

const args = (load: Load): Filter[] => load.mock.calls.map((c) => c[0]);
const lastArg = (load: Load): Filter => {
  const all = args(load);
  expect(all.length).toBeGreaterThan(0);
  return all[all.length - 1];
};
const qValues = (load: Load) => args(load).map((a) => a.q).filter((q) => q !== undefined);

// Let fake time pass inside act so React applies the resulting updates and effects.
async function advance(ms: number) {
  await act(async () => {
    vi.advanceTimersByTime(ms);
  });
}

async function renderList(load: Load) {
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  render(<InvoiceList onOpen={() => {}} load={load} />);
  await advance(0);
  const box = screen.getByLabelText("Search customer");
  return { user, box };
}

// Testing Library's async wrapper ends every user-event call with a setTimeout(0) and only
// advances it when it sees a global `jest`. Under Vitest fake timers that timeout would never
// fire, so expose a minimal `jest` that advances Vitest's fake clock.
const g = globalThis as unknown as { jest?: { advanceTimersByTime: (ms: number) => void } };

describe("InvoiceList customer search", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    g.jest = { advanceTimersByTime: (ms: number) => void vi.advanceTimersByTime(ms) };
  });

  afterEach(() => {
    delete g.jest;
    vi.clearAllTimers();
    vi.useRealTimers();
  });

  // checks: "add a text box labeled "Search customer". When the user types in it, the list reloads through the component's `load` prop with a `q` field holding the trimmed text, once the user has stopped typing for 300 ms"
  it("loads with q only after 300 ms without typing in the Search customer box", async () => {
    const load = makeLoad();
    const { user, box } = await renderList(load);
    expect(load).toHaveBeenCalled();
    expect(load.mock.calls[0][0].q).toBeUndefined();

    await user.type(box, "Glo");
    await advance(200);
    await user.type(box, "bex");
    await advance(299);
    // 499 ms since the first key, but only 299 ms of quiet: no load with the text yet.
    expect(qValues(load)).toEqual([]);

    await advance(1);
    expect(lastArg(load)).toMatchObject({ q: "Globex", page: 1 });
    expect(new Set(qValues(load))).toEqual(new Set(["Globex"]));
  });

  // checks: "with a `q` field holding the trimmed text"
  it("sends the trimmed text as q", async () => {
    const load = makeLoad();
    const { user, box } = await renderList(load);

    await user.type(box, "  Acme Co  ");
    await advance(300);
    expect(lastArg(load)).toMatchObject({ q: "Acme Co", page: 1 });
    expect(new Set(qValues(load))).toEqual(new Set(["Acme Co"]));
  });

  // checks: "Leave `q` out of the `load` call when the box is empty or only spaces."
  it("leaves q out while the box is empty or only spaces, including after a search", async () => {
    const load = makeLoad();
    const { user, box } = await renderList(load);
    expect(args(load)[0].q).toBeUndefined();

    // Only spaces: never a q, however long we wait.
    await user.type(box, "   ");
    await advance(1000);
    for (const a of args(load)) expect(a.q).toBeUndefined();

    // Box now holds "   acme".
    await user.type(box, "acme");
    await advance(300);
    expect(lastArg(load).q).toBe("acme");

    await user.clear(box);
    await user.type(box, "  ");
    await advance(300);
    expect(lastArg(load).q).toBeUndefined();

    await user.type(box, "x");
    await advance(300);
    expect(lastArg(load).q).toBe("x");

    await user.clear(box);
    await advance(300);
    expect(lastArg(load).q).toBeUndefined();

    for (const q of qValues(load)) expect(q.trim()).not.toBe("");
  });

  // checks: "and the list goes back to page 1"
  it("goes back to page 1 when a search runs while on page 2", async () => {
    const load = makeLoad(45);
    const { user, box } = await renderList(load);

    await user.click(screen.getByRole("button", { name: "Next" }));
    await advance(0);
    expect(lastArg(load)).toMatchObject({ page: 2 });
    expect(lastArg(load).q).toBeUndefined();

    await user.type(box, "acme");
    await advance(300);
    expect(lastArg(load)).toMatchObject({ q: "acme", page: 1 });
  });

  // checks: "The existing status filter keeps working together with the search."
  it("keeps the status filter and the search together", async () => {
    const load = makeLoad();
    const { user, box } = await renderList(load);
    const statusFilter = screen.getByLabelText("Status filter");

    await user.selectOptions(statusFilter, "paid");
    await advance(300);
    expect(lastArg(load)).toMatchObject({ status: "paid", page: 1 });

    await user.type(box, "glob");
    await advance(300);
    expect(lastArg(load)).toMatchObject({ status: "paid", q: "glob", page: 1 });

    await user.selectOptions(statusFilter, "sent");
    await advance(300);
    expect(lastArg(load)).toMatchObject({ status: "sent", q: "glob", page: 1 });
  });
});
