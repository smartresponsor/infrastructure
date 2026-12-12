import path from "node:path";
import { scanConsoleRegistrations } from "./console-registration-ast.mjs";

const [root, ...extra] = process.argv.slice(2);
if (!root || extra.length || !path.isAbsolute(root)) {
  console.error("usage: node " + path.basename(process.argv[1]) + " <absolute-catalog-root>");
  process.exit(2);
}
const result = await scanConsoleRegistrations(root);
process.stdout.write(JSON.stringify({
  registrationCount: result.registrations.length,
  registeredNameCount: result.registeredNames.length,
  legacyPairCount: result.legacyPairs.length,
  unresolvedCount: result.unresolved.length,
  unresolved: result.unresolved,
}, null, 2) + "\n");
