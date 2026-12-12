import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";

const here = path.dirname(fileURLToPath(import.meta.url));
const policyRoot = path.resolve(here, "..");
const [catalogRoot, mode, ...extra] = process.argv.slice(2);
if (!catalogRoot || !path.isAbsolute(catalogRoot) || !["--snapshot", "--git"].includes(mode) || extra.length) {
  console.error("usage: npm run qualify -- <absolute-console-root> --snapshot|--git");
  process.exit(2);
}

const steps = [
  ["ast-regression", "console-registration-ast-regression.mjs", []],
  ["catalog-index-regression", "console-tool-catalog-index-regression.mjs", []],
  ["projection-regression", "console-tool-admission-projection-cli-regression.mjs", []],
  ["diff-regression", "validate-capability-admission-diff-regression.mjs", []],
  ["runtime-copy-regression", "validate-runtime-admission-copy-regression.mjs", []],
  ["catalog", "validate-console-tool-catalog.mjs", [catalogRoot]],
  ["projection", "console-tool-admission-projection-cli.mjs", ["--check", catalogRoot, policyRoot]],
  ["admission", "validate-capability-admission.mjs", [catalogRoot, policyRoot]],
  ["runtime-copy", "validate-runtime-admission-copy.mjs", [catalogRoot, policyRoot]],
];
if (mode === "--git") {
  steps.push(["git-diff", "validate-capability-admission-diff.mjs", [catalogRoot, policyRoot]]);
}

const results = [];
for (const [name, script, args] of steps) {
  const child = spawnSync(process.execPath, [path.join(here, script), ...args], {
    cwd: here, encoding: "utf8", timeout: 120000, maxBuffer: 4 * 1024 * 1024,
  });
  const output = child.stdout?.trim() ?? "";
  let ok = !child.error && child.status === 0;
  // A missing upstream is an explicit skip in the legacy diff validator,
  // not a passing qualification of a Git change.
  if (name === "git-diff" && ok) {
    try {
      const report = JSON.parse(output);
      ok = report.ok === true && report.status === "ADMISSION_DIFF_GREEN";
    } catch {
      ok = false;
    }
  }
  results.push({ name, ok, exitCode: child.status, signal: child.signal,
    ...(child.error ? { error: child.error.message } : {}),
    output, stderr: child.stderr?.trim() ?? "" });
  if (!ok) break;
}
const ok = results.length === steps.length && results.every(step => step.ok);
console.log(JSON.stringify({
  ok,
  status: ok ? "CONSOLE_ADMIN_QUALIFICATION_GREEN" : "CONSOLE_ADMIN_QUALIFICATION_FAILED",
  scope: mode === "--git" ? "catalog-and-upstream-diff" : "catalog-snapshot-only",
  gitDiffChecked: mode === "--git" && results.some(step => step.name === "git-diff" && step.ok),
  passed: results.filter(step => step.ok).length,
  required: steps.length,
  results,
}, null, 2));
process.exitCode = ok ? 0 : 1;
