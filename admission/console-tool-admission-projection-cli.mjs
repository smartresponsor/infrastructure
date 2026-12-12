import fs from "node:fs/promises";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import path from "node:path";
import { projectConsoleToolAdmission, stableAdmissionJson } from "./console-tool-admission-projection.mjs";

const [mode, catalogRoot, policyRoot, ...extra] = process.argv.slice(2);
if (!["--check", "--write", "--write-runtime"].includes(mode) || !catalogRoot || !policyRoot || extra.length
    || !path.isAbsolute(catalogRoot) || !path.isAbsolute(policyRoot)) {
  console.error("usage: node console-tool-admission-projection-cli.mjs --check|--write|--write-runtime <absolute-catalog-root> <absolute-policy-root>");
  process.exit(2);
}
const target = path.join(policyRoot, "policy", "console-tool-admission.json");
const projected = await projectConsoleToolAdmission(catalogRoot, policyRoot);
const projectedText = stableAdmissionJson(projected);

if (mode === "--write") {
  await fs.writeFile(target, projectedText, "utf8");
  console.log(JSON.stringify({ ok: true, status: "CONSOLE_TOOL_ADMISSION_PROJECTED", declarationCount: projected.declarations.length }));
  process.exit(0);
}

const current = JSON.parse(await fs.readFile(target, "utf8"));
if (mode === "--write-runtime") {
  // Synchronize only the development checkout's runtime copy.
  assert.deepEqual(current, projected, "Administrative manifest drift; regenerate Infrastructure first");
  const authorityDir = await fs.realpath(path.dirname(target));
  const runtimeDir = await fs.realpath(path.join(catalogRoot, "policy"));
  assert.notEqual(runtimeDir, authorityDir, "Runtime and authoritative policy directories must differ");
  const runtimeTarget = path.join(runtimeDir, "console-tool-admission.json");
  const temporary = path.join(runtimeDir, ".admission-" + randomUUID() + ".tmp");
  // Replace the directory entry, never write through a runtime symlink or hardlink.
  try {
    await fs.writeFile(temporary, projectedText, { flag: "wx" });
    await fs.rename(temporary, runtimeTarget);
  } finally {
    await fs.rm(temporary, { force: true });
  }
  console.log(JSON.stringify({ ok: true, status: "CONSOLE_RUNTIME_ADMISSION_SYNCHRONIZED", declarationCount: projected.declarations.length }));
  process.exit(0);
}

const comparable = ({ schemaVersion, id, status, generatedFrom, overridesFrom, declarations }) => ({
  schemaVersion, id, status, generatedFrom, overridesFrom, declarations,
});

if (JSON.stringify(comparable(current)) !== JSON.stringify(comparable(projected))) {
  console.error(JSON.stringify({
    ok: false,
    status: "CONSOLE_TOOL_ADMISSION_PROJECTION_DRIFT",
    currentCount: current.declarations?.length ?? 0,
    projectedCount: projected.declarations.length,
    overridesFromChanged: current.overridesFrom !== projected.overridesFrom,
  }, null, 2));
  process.exit(1);
}

console.log(JSON.stringify({
  ok: true,
  status: "CONSOLE_TOOL_ADMISSION_PROJECTION_GREEN",
  declarationCount: projected.declarations.length,
  overrideCount: Object.keys(JSON.parse(await fs.readFile(path.join(policyRoot, "policy", "console-tool-admission-overrides.json"), "utf8")).overrides ?? {}).length,
}));
