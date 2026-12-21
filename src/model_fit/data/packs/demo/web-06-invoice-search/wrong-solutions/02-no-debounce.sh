#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 02-no-debounce
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/server/repo/invoices.ts b/server/repo/invoices.ts
index 2e0045c..578a18d 100644
--- a/server/repo/invoices.ts
+++ b/server/repo/invoices.ts
@@ -185,6 +185,7 @@ export interface InvoiceFilter {
   customer_id?: number;
   from?: string;
   to?: string;
+  q?: string;
 }
 
 export function listInvoices(db: Db, f: InvoiceFilter, page: number, pageSize: number) {
@@ -194,10 +195,12 @@ export function listInvoices(db: Db, f: InvoiceFilter, page: number, pageSize: n
   if (f.customer_id) { where.push("i.customer_id = ?"); params.push(f.customer_id); }
   if (f.from) { where.push("i.issue_date >= ?"); params.push(f.from); }
   if (f.to) { where.push("i.issue_date <= ?"); params.push(f.to); }
+  if (f.q) { where.push("lower(c.name) LIKE ? ESCAPE '\\'"); params.push(`%${f.q.toLowerCase().replace(/[\\%_]/g, (m) => `\\${m}`)}%`); }
   const clause = where.length ? `WHERE ${where.join(" AND ")}` : "";
-  const total = (db.prepare(`SELECT COUNT(*) AS n FROM invoices i ${clause}`).get(...params) as { n: number }).n;
+  const from = "FROM invoices i JOIN customers c ON c.id = i.customer_id";
+  const total = (db.prepare(`SELECT COUNT(*) AS n ${from} ${clause}`).get(...params) as { n: number }).n;
   const ids = db
-    .prepare(`SELECT i.id FROM invoices i ${clause} ORDER BY i.issue_date DESC, i.id DESC LIMIT ? OFFSET ?`)
+    .prepare(`SELECT i.id ${from} ${clause} ORDER BY i.issue_date DESC, i.id DESC LIMIT ? OFFSET ?`)
     .all(...params, pageSize, (page - 1) * pageSize) as { id: number }[];
   // TODO: this loads each invoice separately; fine for one page.
   const items = ids.map(({ id }) => {
diff --git a/server/routes/invoices.ts b/server/routes/invoices.ts
index 02c1d30..79409b5 100644
--- a/server/routes/invoices.ts
+++ b/server/routes/invoices.ts
@@ -10,6 +10,7 @@ const listQuery = pageQuery.extend({
   customerId: z.coerce.number().int().positive().optional(),
   from: isoDate.optional(),
   to: isoDate.optional(),
+  q: z.string().max(100).optional(),
 });
 
 const idParam = z.coerce.number().int().positive();
@@ -19,7 +20,7 @@ export function invoiceRoutes(db: Db): Router {
 
   r.get("/", (req, res) => {
     const q = listQuery.parse(req.query);
-    res.json(listInvoices(db, { status: q.status, customer_id: q.customerId, from: q.from, to: q.to }, q.page, q.pageSize));
+    res.json(listInvoices(db, { status: q.status, customer_id: q.customerId, from: q.from, to: q.to, q: q.q }, q.page, q.pageSize));
   });
 
   r.post("/", (req, res) => {
diff --git a/web/src/api.ts b/web/src/api.ts
index 2599b00..2e0cf56 100644
--- a/web/src/api.ts
+++ b/web/src/api.ts
@@ -60,8 +60,8 @@ const qs = (params: Record<string, string | number | undefined>) => {
 
 export const api = {
   searchCustomers: (q: string, page = 1) => call<Page<Customer>>(`/customers${qs({ q, page, pageSize: 10 })}`),
-  listInvoices: (filter: { status?: string; page?: number }) =>
-    call<Page<InvoiceSummary>>(`/invoices${qs({ status: filter.status, page: filter.page ?? 1 })}`),
+  listInvoices: (filter: { status?: string; page?: number; q?: string }) =>
+    call<Page<InvoiceSummary>>(`/invoices${qs({ status: filter.status, page: filter.page ?? 1, q: filter.q })}`),
   // eslint-disable-next-line @typescript-eslint/no-explicit-any
   getInvoice: (id: number) => call<any>(`/invoices/${id}`),
   createInvoice: (body: { customer_id: number; issue_date: string; lines: DraftLine[]; discount: Discount; notes?: string }) =>
diff --git a/web/src/components/InvoiceList.tsx b/web/src/components/InvoiceList.tsx
index 32262c3..17fe5ab 100644
--- a/web/src/components/InvoiceList.tsx
+++ b/web/src/components/InvoiceList.tsx
@@ -1,10 +1,11 @@
 import { useEffect, useState } from "react";
 import { api, type InvoiceSummary, type Page } from "../api";
+import { useDebounce } from "../hooks/useDebounce";
 import { STATUS_LABELS, formatCents } from "../lib/format";
 
 interface Props {
   onOpen: (id: number) => void;
-  load?: (filter: { status?: string; page?: number }) => Promise<Page<InvoiceSummary>>;
+  load?: (filter: { status?: string; page?: number; q?: string }) => Promise<Page<InvoiceSummary>>;
 }
 
 export function InvoiceList({ onOpen, load = api.listInvoices }: Props) {
@@ -12,22 +13,33 @@ export function InvoiceList({ onOpen, load = api.listInvoices }: Props) {
   const [page, setPage] = useState(1);
   const [data, setData] = useState<Page<InvoiceSummary> | null>(null);
   const [error, setError] = useState<string | null>(null);
+  const [search, setSearch] = useState("");
+  const q = useDebounce(search.trim(), 0);
+
+  useEffect(() => {
+    setPage(1);
+  }, [q]);
 
   useEffect(() => {
     let cancelled = false;
-    load({ status: status || undefined, page })
+    const filter: { status?: string; page: number; q?: string } = { status: status || undefined, page };
+    if (q) filter.q = q;
+    load(filter)
       .then((d) => !cancelled && setData(d))
       .catch((e) => !cancelled && setError(String(e)));
     return () => {
       cancelled = true;
     };
-  }, [status, page, load]);
+  }, [status, page, q, load]);
 
   const pages = data ? Math.max(1, Math.ceil(data.total / data.pageSize)) : 1;
 
   return (
     <section>
       <h2>Invoices</h2>
+      <label>
+        Search customer <input aria-label="Search customer" value={search} onChange={(e) => setSearch(e.target.value)} />
+      </label>
       <label>
         Status{" "}
         <select
PATCH_EOF
