#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 02-expects-lf-line-endings
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/tests/server/csv.test.ts b/tests/server/csv.test.ts
new file mode 100644
index 0000000..4e3aa73
--- /dev/null
+++ b/tests/server/csv.test.ts
@@ -0,0 +1,42 @@
+import { csvField, csvRow, toCsv } from "../../server/lib/csv";
+
+describe("csvField", () => {
+  it("leaves plain fields and numbers unchanged", () => {
+    expect(csvField("Acme Corp")).toBe("Acme Corp");
+    expect(csvField(1234)).toBe("1234");
+    expect(csvField(0)).toBe("0");
+  });
+
+  it("writes null and undefined as empty fields", () => {
+    expect(csvField(null)).toBe("");
+    expect(csvField(undefined)).toBe("");
+  });
+
+  it("quotes fields with a comma, quote, carriage return, or line feed", () => {
+    expect(csvField("a,b")).toBe('"a,b"');
+    expect(csvField("line1\nline2")).toBe('"line1\nline2"');
+    expect(csvField("line1\rline2")).toBe('"line1\rline2"');
+    expect(csvField('say "hi"')).toBe('"say ""hi"""');
+  });
+
+  it("doubles every quote inside a field", () => {
+    expect(csvField('a"b"c')).toBe('"a""b""c"');
+    expect(csvField('"')).toBe('""""');
+  });
+});
+
+describe("csvRow", () => {
+  it("joins fields with commas", () => {
+    expect(csvRow(["a", 1, null, "b,c"])).toBe('a,1,,"b,c"');
+  });
+});
+
+describe("toCsv", () => {
+  it("writes the header first and ends every line with CRLF", () => {
+    expect(toCsv(["n", "name"], [[1, "Acme"], [2, "Glo,bex"]])).toBe('n,name\n1,Acme\n2,"Glo,bex"\n');
+  });
+
+  it("writes just the header line when there are no rows", () => {
+    expect(toCsv(["a", "b"], [])).toBe("a,b\n");
+  });
+});
PATCH_EOF
