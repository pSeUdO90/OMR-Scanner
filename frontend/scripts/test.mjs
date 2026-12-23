import { build, stop } from "esbuild";
import { mkdtemp, writeFile, unlink, rmdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";

// Bundle the real TypeScript modules for Node's test runner; no browser or
// separate copy of the layout calculations is needed.
const directory = await mkdtemp(join(tmpdir(), "omr-frontend-tests-"));
const bundle = join(directory, "frontend.test.mjs");
try {
  const result = await build({
    entryPoints: ["tests/frontend.test.mjs"],
    bundle: true,
    platform: "node",
    format: "esm",
    banner: {js:"import { createRequire } from 'node:module'; const require = createRequire(import.meta.url);"},
    write: false,
    define: { "process.env.NODE_ENV": '"test"' },
  });
  await writeFile(bundle, result.outputFiles[0].text);
  const run = spawnSync(process.execPath, ["--test", bundle, "tests/academicConnection.test.mjs"], { stdio: "inherit" });
  if (run.error) throw run.error;
  process.exitCode = run.status ?? 1;
} finally {
  stop();
  await unlink(bundle).catch(() => undefined);
  await rmdir(directory);
}
