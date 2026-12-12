import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFile, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";

const root = await mkdtemp(path.join(os.tmpdir(), "console-admission-projection-cli-"));
const adminRoot = path.join(root, "admin");
const manifestPath = path.join(adminRoot, "policy", "console-tool-admission.json");
const overridesFrom = "policy/console-tool-admission-overrides.json";

function run(mode, roots = [root, adminRoot]) {
  const result = spawnSync(process.execPath, ["tool/console-tool-admission-projection-cli.mjs", mode, ...roots], {
    cwd: root, encoding: "utf8", timeout: 10000,
  });
  assert.ifError(result.error);
  return result;
}

async function writeJson(relative, value, targetRoot = root) {
  await writeFile(path.join(targetRoot, relative), JSON.stringify(value, null, 2) + "\n");
}

try {
  await mkdir(path.join(root, "tool"));
  await mkdir(path.join(root, "policy"));
  await mkdir(path.join(adminRoot, "policy"), { recursive: true });
  for (const file of ["console-tool-admission-projection-cli.mjs", "console-tool-admission-projection.mjs"]) {
    await copyFile(new URL(file, import.meta.url), path.join(root, "tool", file));
  }

  await writeJson("policy/console-tool-catalog-index.json", { fragments: ["policy/catalog.json"] });
  await writeJson("policy/catalog.json", { tools: [{ canonicalName: "read_.example.fixture.status" }] });
  await writeJson(overridesFrom, { overrides: {} }, adminRoot);
  assert.equal(run("--write", []).status, 2, "Missing explicit roots must fail");
  const written = run("--write");
  assert.equal(written.status, 0, written.stderr);
  const original = await readFile(manifestPath, "utf8");
  const manifest = JSON.parse(original);
  assert.equal(manifest.overridesFrom, overridesFrom);
  const runtimePath = path.join(root, "policy/console-tool-admission.json");
  const runtimeWritten = run("--write-runtime");
  assert.equal(runtimeWritten.status, 0, runtimeWritten.stderr);
  assert.equal(JSON.parse(runtimeWritten.stdout).status, "CONSOLE_RUNTIME_ADMISSION_SYNCHRONIZED");
  assert.equal(await readFile(runtimePath, "utf8"), original);
  assert.equal(await readFile(manifestPath, "utf8"), original);
  const unchanged = run("--check");
  assert.equal(unchanged.status, 0, unchanged.stderr);
  assert.equal(JSON.parse(unchanged.stdout).status, "CONSOLE_TOOL_ADMISSION_PROJECTION_GREEN");

  for (const [variant, broken] of [
    ["wrong", { ...manifest, overridesFrom: "policy/unrelated.json" }],
    ["missing", Object.fromEntries(Object.entries(manifest).filter(([key]) => key !== "overridesFrom"))],
  ]) {
    await writeJson("policy/console-tool-admission.json", broken, adminRoot);
    const before = await readFile(manifestPath, "utf8");
    const checked = run("--check");
    assert.equal(checked.status, 1, `Override source (${variant}) must drift: ${checked.stdout}${checked.stderr}`);
    const diagnostic = JSON.parse(checked.stderr);
    assert.equal(diagnostic.status, "CONSOLE_TOOL_ADMISSION_PROJECTION_DRIFT");
    assert.equal(diagnostic.overridesFromChanged, true);
    assert.equal(diagnostic.currentCount, 1);
    assert.equal(diagnostic.projectedCount, 1);
    assert.equal(await readFile(manifestPath, "utf8"), before, "--check must not rewrite the manifest");
    assert.notEqual(run("--write-runtime").status, 0, "Drift must reject runtime synchronization");
    assert.equal(await readFile(runtimePath, "utf8"), original, "Drift must not rewrite runtime");
    assert.equal(await readFile(manifestPath, "utf8"), before, "Drift must not rewrite authority");
  }
  await writeFile(manifestPath, original);
  await writeFile(runtimePath, "stale");
  assert.equal(run("--write-runtime").status, 0);
  assert.equal(await readFile(runtimePath, "utf8"), original);
  assert.equal(await readFile(manifestPath, "utf8"), original);
  await copyFile(path.join(root, "policy/catalog.json"), path.join(adminRoot, "policy/catalog.json"));
  await copyFile(path.join(root, "policy/console-tool-catalog-index.json"), path.join(adminRoot, "policy/console-tool-catalog-index.json"));
  const same = run("--write-runtime", [adminRoot, adminRoot]);
  assert.notEqual(same.status, 0);
  assert.match(same.stderr, /directories must differ/);
  assert.equal(await readFile(manifestPath, "utf8"), original);
  console.log("CONSOLE_ADMISSION_OVERRIDE_PROVENANCE_REGRESSION_PASS");
  console.log("CONSOLE_RUNTIME_ADMISSION_SYNCHRONIZATION_PASS");
} finally {
  await rm(root, { recursive: true, force: true });
}
