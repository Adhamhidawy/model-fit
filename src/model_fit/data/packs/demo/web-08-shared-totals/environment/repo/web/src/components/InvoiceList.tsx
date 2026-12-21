import { useEffect, useState } from "react";
import { api, type InvoiceSummary, type Page } from "../api";
import { STATUS_LABELS, formatCents } from "../lib/format";

interface Props {
  onOpen: (id: number) => void;
  load?: (filter: { status?: string; page?: number }) => Promise<Page<InvoiceSummary>>;
}

export function InvoiceList({ onOpen, load = api.listInvoices }: Props) {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<InvoiceSummary> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    load({ status: status || undefined, page })
      .then((d) => !cancelled && setData(d))
      .catch((e) => !cancelled && setError(String(e)));
    return () => {
      cancelled = true;
    };
  }, [status, page, load]);

  const pages = data ? Math.max(1, Math.ceil(data.total / data.pageSize)) : 1;

  return (
    <section>
      <h2>Invoices</h2>
      <label>
        Status{" "}
        <select
          aria-label="Status filter"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All</option>
          {Object.entries(STATUS_LABELS).map(([v, label]) => (
            <option key={v} value={v}>{label}</option>
          ))}
        </select>
      </label>
      {error && <p role="alert">{error}</p>}
      {!data ? (
        <p>Loading…</p>
      ) : data.items.length === 0 ? (
        <p>No invoices.</p>
      ) : (
        <table>
          <thead>
            <tr><th>Number</th><th>Customer</th><th>Issued</th><th>Due</th><th>Status</th><th>Total</th><th>Balance</th></tr>
          </thead>
          <tbody>
            {data.items.map((inv) => (
              <tr key={inv.id} onClick={() => onOpen(inv.id)} className="clickable">
                <td>{inv.number ?? "—"}</td>
                <td>{inv.customer_name}</td>
                <td>{inv.issue_date}</td>
                <td>{inv.due_date}</td>
                <td>{STATUS_LABELS[inv.status] ?? inv.status}</td>
                <td className="num">{formatCents(inv.total_cents)}</td>
                <td className="num">{formatCents(inv.balance_cents)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <nav aria-label="Pages">
        <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
        <span>
          Page {page} of {pages}
        </span>
        <button disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</button>
      </nav>
    </section>
  );
}
