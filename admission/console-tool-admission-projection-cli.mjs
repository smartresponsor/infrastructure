import fs from "node:fs/promises";
import path from "node:path";
import { projectConsoleToolAdmission, stableAdmissionJson } from "./console-tool-admission-projection.mjs";

const [mode, catalogRoot, policyRoot, ...extra] = process.argv.slice(2);
if (!["--check", "--write"].includes(mode) || !catalogRoot || !policyRoot || extra.length
    || !path.isAbsolute(catalogRoot) || !path.isAbsolute(policyRoot)) {
  console.error("usage: node console-tool-admission-projection-cli.mjs --check|--write <absolute-catalog-root> <absolute-policy-root>");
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
