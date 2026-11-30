// Preloaded into jest runs (NODE_OPTIONS --require) by record_js.mjs. @swc/jest inlines source
// maps only when `sourceMaps` is unset, so a project that sets `sourceMaps: true` keeps the map
// inside jest and the debugger sees compiled lines. This forces "inline" and changes nothing
// else; it does nothing unless @swc/jest is loaded. ts-jest and babel-jest inline their own.
const Module = require("node:module");

const load = Module._load;
Module._load = function (request, ...rest) {
  const loaded = load.call(this, request, ...rest);
  if (/[\\/]@swc[\\/]jest([\\/]|$)/.test(request) && typeof loaded?.createTransformer === "function" && !loaded.createTransformer.inlined) {
    const createTransformer = loaded.createTransformer;
    // shortcut: with no options @swc/jest reads .swcrc itself, so its sourceMaps stay as written.
    loaded.createTransformer = Object.assign(
      (options) => createTransformer(options && Object.keys(options).length ? { ...options, sourceMaps: "inline" } : options),
      { inlined: true },
    );
  }
  return loaded;
};
