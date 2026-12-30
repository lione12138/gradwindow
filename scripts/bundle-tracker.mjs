// Called by build-site before the asset fingerprints are calculated.
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { build, transform } from "esbuild";
import { buildSearchParts } from "./search-parts.mjs";

const output = process.argv[2];
const app = join(output, "app.js");
const home = join(output, "index.html");
const [bundle, css, html, routing] = await Promise.all([
  build({
    entryPoints: [app, join(output, "account-focus.js")],
    outdir: output,
    allowOverwrite: true,
    bundle: true,
    // Keep both account features out of the public tracker entry point.
    external: ["./application-materials.js", "./account-focus.js"],
    format: "esm",
    minify: true,
    charset: "utf8",
    target: "es2020",
    write: false,
  }),
  readFile(join(output, "styles.css"), "utf8"),
  readFile(home, "utf8"),
  buildSearchParts(output),
]);

// Reuse the same labels for the controls shown while the main module loads.
// The standalone translation table has no imports or DOM side effects.
const strings = await readFile(join(output, "i18n.js"));
const { I18N } = await import(
  "data:text/javascript;base64," + strings.toString("base64")
);
const firstLabels = Object.fromEntries(
  Object.entries(I18N.zh).filter(([key]) =>
    /^(nav|status|ranking|all[A-Z]|signIn$|browseUniversities$|heroSearchPlaceholder$)/.test(
      key,
    ),
  ),
);
const labels = JSON.stringify(firstLabels).replaceAll("<", "\\u003c");

// The public stylesheet serves every page. Omit only explicitly marked
// sections from this HTML copy, never infer usage from the initial DOM.
function trackerStyles(source) {
  let omitted = null;
  const kept = [];
  for (const line of source.split(/\r?\n/)) {
    if (!line.includes("tracker-omit:")) {
      if (!omitted) kept.push(line);
      continue;
    }
    const marker = /^\/\* tracker-omit:(begin|end) ([a-z-]+) \*\/$/.exec(
      line.trim(),
    );
    if (!marker) throw new Error(`Invalid stylesheet marker: ${line}`);
    const [, action, name] = marker;
    if (action === "begin") {
      if (omitted) throw new Error(`Nested stylesheet marker: ${line}`);
      omitted = name;
    } else {
      if (omitted !== name)
        throw new Error(`Unmatched stylesheet end: ${line}`);
      omitted = null;
    }
  }
  if (omitted) throw new Error(`Unclosed stylesheet section: ${omitted}`);
  return kept.join("\n");
}

// Keep the generated preview readable even when a stylesheet request stalls.
// CSS URLs resolve relative to the same directory as the original file.
const { code } = await transform(trackerStyles(css), {
  loader: "css",
  charset: "utf8",
  minifyWhitespace: true,
});
const stylesheet = '<link rel="stylesheet" href="./styles.css" />';
const body = "<body>";
if (
  html.split(stylesheet).length !== 2 ||
  html.split(body).length !== 2 ||
  /<\/style/i.test(code)
) {
  throw new Error("Cannot safely inline the tracker stylesheet");
}
await Promise.all([
  ...bundle.outputFiles.map((file) => writeFile(file.path, file.contents)),
  writeFile(
    home,
    html
      .replace("/* GRADWINDOW_SEARCH_PART */", () => routing)
      .replace("/* GRADWINDOW_LABELS */ null", () => labels)
      // Chromium defers painting until the body has started. Keep the full
      // style before the board, but let slow-load links paint during transfer.
      .replace(stylesheet, "")
      .replace(body, () => `${body}<style>${code}</style>`),
  ),
]);
