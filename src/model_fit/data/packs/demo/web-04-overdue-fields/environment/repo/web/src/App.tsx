import { useEffect, useState } from "react";
import { api } from "./api";
import { AgingReport } from "./components/AgingReport";
import { InvoiceDetail } from "./components/InvoiceDetail";
import { InvoiceForm } from "./components/InvoiceForm";
import { InvoiceList } from "./components/InvoiceList";

type Route = { name: "list" } | { name: "new" } | { name: "invoice"; id: number } | { name: "aging" };

function parseHash(hash: string): Route {
  const m = /^#\/invoices\/(\d+)$/.exec(hash);
  if (m) return { name: "invoice", id: Number(m[1]) };
  if (hash === "#/new") return { name: "new" };
  if (hash === "#/aging") return { name: "aging" };
  return { name: "list" };
}

export function App() {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));

  useEffect(() => {
    const onHash = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const go = (hash: string) => {
    window.location.hash = hash;
  };

  return (
    <div className="app">
      <header>
        <strong>Ledgerly</strong>
        <nav>
          <a href="#/">Invoices</a> <a href="#/new">New invoice</a> <a href="#/aging">Aging</a>
        </nav>
      </header>
      <main>
        {route.name === "list" && <InvoiceList onOpen={(id) => go(`#/invoices/${id}`)} />}
        {route.name === "invoice" && <InvoiceDetail id={route.id} onBack={() => go("#/")} />}
        {route.name === "aging" && <AgingReport />}
        {route.name === "new" && (
          <InvoiceForm
            onSubmit={async (draft) => {
              const created = await api.createInvoice(draft);
              go(`#/invoices/${created.id}`);
            }}
          />
        )}
      </main>
    </div>
  );
}
