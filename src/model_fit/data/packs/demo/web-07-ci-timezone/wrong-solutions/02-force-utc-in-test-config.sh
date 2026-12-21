#!/bin/bash
# harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
# near-miss: 02-force-utc-in-test-config
set -e
cd /app
git apply --whitespace=nowarn <<'PATCH_EOF'
diff --git a/vite.config.ts b/vite.config.ts
index 6f19380..0e15c00 100644
--- a/vite.config.ts
+++ b/vite.config.ts
@@ -8,6 +8,7 @@ export default defineConfig({
   server: { proxy: { "/api": "http://localhost:4000" } },
   test: {
     root: ".",
+    env: { TZ: "UTC" },
     globals: true,
     projects: [
       {
PATCH_EOF
