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
    entryPoints: [app],
    bundle: true,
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
    /^(nav|status|ranking|all[A-Z]|signIn$|browseUniversities$|heroSearchPlaceholder$)/.test(key),
  ),
);
const labels = JSON.stringify(firstLabels).replaceAll("<", "\\u003c");

// Keep the generated preview readable even when a stylesheet request stalls.
// CSS URLs resolve relative to the same directory as the original file.
const { code } = await transform(css, {
  loader: "css",
  charset: "utf8",
  minifyWhitespace: true,
});
const stylesheet = '<link rel="stylesheet" href="./styles.css" />';
if (html.split(stylesheet).length !== 2 || /<\/style/i.test(code)) {
  throw new Error("Cannot safely inline the tracker stylesheet");
}
await Promise.all([
  writeFile(app, bundle.outputFiles[0].contents),
  writeFile(
    home,
    html
      .replace("/* GRADWINDOW_SEARCH_PART */", () => routing)
      .replace("/* GRADWINDOW_LABELS */ null", () => labels)
      .replace(stylesheet, () => `<style>${code}</style>`),
  ),
]);
