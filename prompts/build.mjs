import { readFile, readdir, writeFile, mkdir } from "node:fs/promises";
import { createHash } from "node:crypto";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = dirname(fileURLToPath(import.meta.url));
const CORE_FILES = ["00_identity.md", "10_rules.md", "20_style.md"];
const MODULES_DIR = join(ROOT, "modules");
const OUT_DIR = join(ROOT, ".build");
const SEPARATOR = "\n\n---\n\n";
const TOKEN_WARN_THRESHOLD = 6000;

async function readOptional(path) {
  try {
    return await readFile(path, "utf8");
  } catch (err) {
    if (err.code === "ENOENT") return "";
    throw err;
  }
}

async function listModules() {
  let entries;
  try {
    entries = await readdir(MODULES_DIR, { withFileTypes: true });
  } catch (err) {
    if (err.code === "ENOENT") return [];
    throw err;
  }
  return entries
    .filter((entry) => entry.isFile() && entry.name.endsWith(".md") && !entry.name.startsWith("_"))
    .map((entry) => entry.name)
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
}

const modules = await listModules();
const files = [...CORE_FILES, ...modules.map((name) => `modules/${name}`)];

const parts = [];
for (const rel of files) {
  const content = (await readFile(join(ROOT, rel), "utf8")).trim();
  if (content) parts.push(content);
}

const system = `${parts.join(SEPARATOR)}\n`;
const prefill = (await readOptional(join(ROOT, "prefill.md"))).trim();
const tokens = Math.ceil(system.length / 4);

if (tokens > TOKEN_WARN_THRESHOLD) {
  console.error(`warning: system prompt is about ${tokens} tokens, above ${TOKEN_WARN_THRESHOLD}`);
}

const hash = createHash("sha256").update(system).update("\0").update(prefill).digest("hex").slice(0, 12);
const meta = { hash, tokens, files };

await mkdir(OUT_DIR, { recursive: true });
await writeFile(join(OUT_DIR, "system.md"), system, "utf8");
await writeFile(join(OUT_DIR, "prefill.md"), prefill, "utf8");
await writeFile(join(OUT_DIR, "meta.json"), `${JSON.stringify(meta, null, 2)}\n`, "utf8");

console.log(`built ${files.length} files, ~${tokens} tokens, hash ${hash}`);
