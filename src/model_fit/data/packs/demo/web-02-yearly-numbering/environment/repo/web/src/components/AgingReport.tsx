import { useEffect, useState } from "react";
import { api } from "../api";
import { formatCents } from "../lib/format";

export function AgingReport() {
  const [asOf, setAsOf] = useState("");
  const [data, setData] = useState<Awaited<ReturnType<typeof api.aging>> | null>(null);

  useEffect(() => {
    api.aging(asOf || undefined).then(setData);
  }, [asOf]);

  return (
    <section>
      <h2>Aging</h2>
      <label>
        As of <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
      </label>
      {data && (
        <table>
          <thead>
            <tr><th>Days past due</th><th>Invoices</th><th>Open balance</th></tr>
          </thead>
          <tbody>
            {data.buckets.map((b) => (
              <tr key={b.label}>
                <td>{b.label}</td>
                <td className="num">{b.count}</td>
                <td className="num">{formatCents(b.balance_cents)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
