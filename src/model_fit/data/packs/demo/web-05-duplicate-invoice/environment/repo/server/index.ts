import { mkdirSync } from "node:fs";
import { createApp } from "./app";
import { openDb } from "./db";

const port = Number(process.env.PORT ?? 4000);
const dbPath = process.env.LEDGERLY_DB ?? "data/ledgerly.db";
if (dbPath !== ":memory:") mkdirSync("data", { recursive: true });

const app = createApp(openDb(dbPath));
app.listen(port, () => {
  console.log(`ledgerly api on http://localhost:${port}`);
});
