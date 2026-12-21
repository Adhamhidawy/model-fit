import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { InvoiceList } from "../../web/src/components/InvoiceList";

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

describe("InvoiceList", () => {
  it("renders rows and opens one on click", async () => {
    const onOpen = vi.fn();
    const load = vi.fn().mockResolvedValue({ items: [row(1), row(2)], page: 1, pageSize: 20, total: 2 });
    render(<InvoiceList onOpen={onOpen} load={load} />);
    await userEvent.click(await screen.findByText("INV-2026-0002"));
    expect(onOpen).toHaveBeenCalledWith(2);
  });

  it("asks for the chosen status", async () => {
    const load = vi.fn().mockResolvedValue({ items: [], page: 1, pageSize: 20, total: 0 });
    render(<InvoiceList onOpen={() => {}} load={load} />);
    await userEvent.selectOptions(screen.getByLabelText("Status filter"), "paid");
    await waitFor(() => expect(load).toHaveBeenLastCalledWith({ status: "paid", page: 1 }));
  });
});
