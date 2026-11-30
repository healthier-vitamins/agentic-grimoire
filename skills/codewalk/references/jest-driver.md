# Jest driver

Use this driver when a workflow's entry is a jest test and either of these is true:

- the project root also has vitest installed, so `record_js.mjs` runs the test under vitest;
- the project's jest transform (SWC or ts-jest) emits no inline source maps, so the recording's
  line numbers are compiled lines, not lines of the `.ts` source.

Save it as `.codewalk/<section>/drivers/<workflow>.mjs` and pass that path as `--entry`. It
runs jest in the recorder's own Node process, so the recorder attaches to it, and it turns on
inline source maps so lines map back to the source.

```js
import { readFileSync } from "node:fs";
import path from "node:path";
import jest from "jest";

const projectRoot = path.resolve("<app folder that holds jest.config>");
const swc = JSON.parse(readFileSync(path.join(projectRoot, ".spec.swcrc"), "utf8"));
swc.swcrc = false;
swc.sourceMaps = "inline";
const config = {
  rootDir: projectRoot,
  preset: "<the preset path from jest.config, relative to rootDir>",
  testEnvironment: "node",
  transform: { "^.+\\.[tj]s$": ["@swc/jest", swc] },
  moduleFileExtensions: ["ts", "js"]
};
await jest.run([
  "--config", JSON.stringify(config), "--runInBand", "--no-cache",
  "<test file>", "-t", "<test name>"
]);
```

Copy every other setting the project's `jest.config` needs (more `transform` entries,
`moduleNameMapper`, `setupFiles`). `jest` is a CommonJS package, so import its default
export and call `jest.run`. For ts-jest, set `sourceMap: true` and `inlineSourceMap: true` in
its `tsconfig` option instead of the SWC lines.

The driver changes only how this one run is compiled. The project's tests and config stay
as they are.
