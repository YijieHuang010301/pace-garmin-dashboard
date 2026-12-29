import { readFile, writeFile } from "node:fs/promises";

const source = await readFile(new URL("../static/intervals.js", import.meta.url), "utf8");
await writeFile(new URL("./lib/intervals.generated.js", import.meta.url),
  source + "\nmodule.exports = paceIntervals;\n");
