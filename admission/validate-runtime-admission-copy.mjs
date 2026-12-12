import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { createHash } from "node:crypto";
import { pathToFileURL } from "node:url";
import { projectConsoleToolAdmission, stableAdmissionJson } from "./console-tool-admission-projection.mjs";

export async function checkRuntimeAdmission(catalogRoot, policyRoot) {
  if (!path.isAbsolute(catalogRoot) || !path.isAbsolute(policyRoot)) {
    throw new Error("Explicit absolute catalog and policy roots required");
  }
  const relative = "policy/console-tool-admission.json";
  const projected = stableAdmissionJson(await projectConsoleToolAdmission(catalogRoot, policyRoot));
  const authority = await readFile(path.join(policyRoot, relative), "utf8");
  const runtime = await readFile(path.join(catalogRoot, relative), "utf8");
  // JSON property order and whitespace are not part of runtime semantics.
  assert.deepEqual(JSON.parse(authority), JSON.parse(projected), "Administrative manifest drift");
  assert.deepEqual(JSON.parse(runtime), JSON.parse(authority), "Console runtime admission copy drift");
  return {
    ok: true,
    status: "CONSOLE_RUNTIME_ADMISSION_PARITY_GREEN",
    declarationCount: JSON.parse(authority).declarations.length,
    projectedSha256: createHash("sha256").update(projected).digest("hex"),
    runtimeByteParity: runtime === authority,
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  const [catalogRoot, policyRoot, ...extra] = process.argv.slice(2);
  if (!catalogRoot || !policyRoot || extra.length) {
    console.error("usage: node validate-runtime-admission-copy.mjs <absolute-catalog-root> <absolute-policy-root>");
    process.exit(2);
  }
  try {
    console.log(JSON.stringify(await checkRuntimeAdmission(catalogRoot, policyRoot)));
  } catch (error) {
    console.error(JSON.stringify({ ok: false, status: "CONSOLE_RUNTIME_ADMISSION_PARITY_FAILED", error: error.message }));
    process.exitCode = 1;
  }
}
