import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import os from "node:os";

// Validator remains in Infrastructure; fixture contains only consumer inputs.
const root = await mkdtemp(path.join(os.tmpdir(), "catalog-index-fixture-"));
const fragment = "policy/fixture.json";
const tool = "read_.fixture.catalog.status";
const validator = fileURLToPath(new URL("./validate-console-tool-catalog.mjs", import.meta.url));
const write = (relative, value) => writeFile(path.join(root, relative), value);
const writeJson = (relative, value) => write(relative, JSON.stringify(value));
const writeIndex = fragments => writeJson("policy/console-tool-catalog-index.json", { rootNamespace: "none", fragments });
function run() {
  const result = spawnSync(process.execPath, [validator, root],
    { cwd: root, encoding: "utf8", timeout: 30000 });
  assert.ifError(result.error);
  return result;
}

try {
  for (const directory of ["policy", "src/tool"]) await mkdir(path.join(root, directory), { recursive: true });
  await write("src/index.ts", 'import "./tool/fixture.js";');
  await write("src/tool/fixture.ts", `server.registerTool(${JSON.stringify(tool)}, {}, () => ({}));`);
  await write("src/tool/catalog.ts", `export const consoleToolNames = [${JSON.stringify(tool)}];`);
  await write("src/tool/common.ts",
    'export const contractMarkers = "outputSchema: consoleToolOutputSchema structuredContent .passthrough()";');
  await writeJson(fragment, { rootNamespace: "none", tools: [{ canonicalName: tool, risk: "read_" }] });

  await writeIndex([fragment]);
  const single = run();
  assert.equal(single.status, 0, single.stderr);
  assert.equal(JSON.parse(single.stdout).fragment_count, 1);

  await writeIndex([fragment, fragment]);
  const duplicate = run();
  assert.equal(duplicate.status, 1, `duplicate fragment must be rejected: ${duplicate.stdout}${duplicate.stderr}`);
  assert.equal(duplicate.stdout, "");
  const failure = JSON.parse(duplicate.stderr);
  assert.equal(failure.ok, false);
  assert.deepEqual(failure.errors, [`catalog index lists the fragment more than once: ${fragment}`]);
  console.log("CONSOLE_TOOL_CATALOG_INDEX_REGRESSION_PASS");
} finally {
  await rm(root, { recursive: true, force: true });
}
