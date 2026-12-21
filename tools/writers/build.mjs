// Run npm ci && node build.mjs here only when updating the offline writers.
import { build } from "esbuild";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
const out = "../../metir/static/";
const { metafile } = await build({
  entryPoints: ["export.js"],
  bundle: true,
  minify: true,
  metafile: true,
  outfile: out + "writers.js",
  external: ["canvg", "dompurify", "html2canvas"],
});
// Only the SVG API is used. jsPDF's optional HTML and canvas plugins are excluded.
const names = new Set(
  Object.keys(Object.values(metafile.outputs)[0].inputs)
    .map((k) => k.match(/^node_modules\/((?:@[^/]+\/)?[^/]+)/)?.[1])
    .filter(Boolean),
);
const read = (file) => readFileSync(file, "utf8");
const notices = [...names].sort().map((name) => {
  const root = "node_modules/" + name + "/";
  const license = readdirSync(root).find((f) => /^licen[sc]e/i.test(f));
  return (
    name +
    " " +
    JSON.parse(read(root + "package.json")).version +
    "\n" +
    read(root + license)
      .trim()
      .replace(/ +$/gm, "")
  );
});
writeFileSync(out + "writers-LICENSE.txt", notices.join("\n\n") + "\n");
