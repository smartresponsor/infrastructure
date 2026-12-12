import assert from "node:assert/strict";
import { mkdir, mkdtemp, rm, writeFile, readFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { checkRuntimeAdmission } from "./validate-runtime-admission-copy.mjs";
import { projectConsoleToolAdmission, stableAdmissionJson } from "./console-tool-admission-projection.mjs";

const tmp = await mkdtemp(path.join(os.tmpdir(), "runtime-admission-parity-"));
const catalog = path.join(tmp, "console");
const admin = path.join(tmp, "infra");
const relative = "policy/console-tool-admission.json";
const write = (root, file, value) => writeFile(path.join(root, file), JSON.stringify(value, null, 2) + "\n");
try {
  for (const root of [catalog, admin]) await mkdir(path.join(root, "policy"), { recursive: true });
  await write(catalog, "policy/console-tool-catalog-index.json", { fragments: ["policy/catalog.json"] });
  await write(catalog, "policy/catalog.json", { tools: [{ canonicalName: "read_.fixture.status" }] });
  await write(admin, "policy/console-tool-admission-overrides.json", { overrides: {} });
  const manifest = await projectConsoleToolAdmission(catalog, admin);
  await writeFile(path.join(admin, relative), stableAdmissionJson(manifest));
  await writeFile(path.join(catalog, relative), stableAdmissionJson(manifest));
  assert.equal((await checkRuntimeAdmission(catalog, admin)).runtimeByteParity, true);
  await writeFile(path.join(catalog, relative), JSON.stringify(manifest));
  assert.equal((await checkRuntimeAdmission(catalog, admin)).runtimeByteParity, false);
  const drift = structuredClone(manifest);
  drift.declarations[0].consumers = ["runner"];
  await write(catalog, relative, drift);
  const before = await readFile(path.join(catalog, relative), "utf8");
  await assert.rejects(checkRuntimeAdmission(catalog, admin), /runtime admission copy drift/);
  assert.equal(await readFile(path.join(catalog, relative), "utf8"), before);
  await write(admin, relative, drift);
  await assert.rejects(checkRuntimeAdmission(catalog, admin), /Administrative manifest drift/);
  await assert.rejects(checkRuntimeAdmission("relative", admin), /absolute/);
  console.log("CONSOLE_RUNTIME_ADMISSION_PARITY_REGRESSION_PASS");
} finally {
  await rm(tmp, { recursive: true, force: true });
}
