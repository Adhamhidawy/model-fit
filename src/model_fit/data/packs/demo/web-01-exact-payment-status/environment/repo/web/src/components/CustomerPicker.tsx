import { useEffect, useState } from "react";
import { api, type Customer } from "../api";
import { useDebounce } from "../hooks/useDebounce";

interface Props {
  value: Customer | null;
  onChange: (c: Customer | null) => void;
  search?: (q: string) => Promise<{ items: Customer[] }>;
}

// Module-level so the effect below doesn't see a new function on every render.
const defaultSearch = (q: string) => api.searchCustomers(q);

export function CustomerPicker({ value, onChange, search = defaultSearch }: Props) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Customer[]>([]);
  const debounced = useDebounce(query, 250);

  useEffect(() => {
    let cancelled = false;
    if (debounced.trim().length < 2) {
      setResults((r) => (r.length ? [] : r));
      return;
    }
    search(debounced.trim()).then((page) => {
      if (!cancelled) setResults(page.items);
    });
    return () => {
      cancelled = true;
    };
  }, [debounced, search]);

  if (value) {
    return (
      <div className="picked">
        <span>{value.name}</span> <small>{value.email}</small>{" "}
        <button type="button" onClick={() => onChange(null)}>
          Change
        </button>
      </div>
    );
  }

  return (
    <div className="picker">
      <input
        aria-label="Customer"
        placeholder="Search customers by name or email"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {results.length > 0 && (
        <ul role="listbox">
          {results.map((c) => (
            <li key={c.id} role="option" aria-selected={false} onClick={() => onChange(c)}>
              {c.name} <small>{c.email}</small>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
