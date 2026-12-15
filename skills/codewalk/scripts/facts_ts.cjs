// What the names in a JS or TS file mean, for the code walk's popups.
//     echo '{"a.tsx": "<source>"}' | node facts_ts.cjs <project root>   ->   {"a.tsx": {functions, statements, names}}
// The shapes are the same as python_facts() in puzzle.py. It uses the project's own `typescript`.
const ts = require(require.resolve("typescript", { paths: [process.argv[2]] }));

function factsOf(file, text) {
  const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
  const host = { ...ts.createCompilerHost({}), getSourceFile: (name) => (name === file ? source : undefined) };
  const checker = ts.createProgram([file], { noResolve: true, noLib: true, jsx: ts.JsxEmit.Preserve }, host).getTypeChecker();
  const place = (position) => { const at = source.getLineAndCharacterOfPosition(position); return [at.line + 1, at.character]; };
  const lineOf = (position) => place(position)[0];
  const rangeOf = (node) => [lineOf(node.getStart()), lineOf(node.end)];

  // `const findCard = useCallback(() => ...)` is findCard; `useEffect(() => ...)` is "useEffect callback".
  function nameOf(fn) {
    if (fn.name) return fn.name.getText();
    let up = fn.parent, wrapper = "";
    while (ts.isCallExpression(up) || ts.isParenthesizedExpression(up)) {
      if (ts.isCallExpression(up)) wrapper = up.expression.getText().split(".").pop();
      up = up.parent;
    }
    if ((ts.isVariableDeclaration(up) || ts.isPropertyAssignment(up)) && ts.isIdentifier(up.name) && (!wrapper || /^use(Callback|StableCallback)$/.test(wrapper))) return up.name.text;
    return wrapper ? `${wrapper} callback` : "callback";
  }

  const functions = [], statements = [], names = [];
  const ASSIGNS = new Set([ts.SyntaxKind.EqualsToken, ts.SyntaxKind.PlusEqualsToken, ts.SyntaxKind.MinusEqualsToken]);

  // The function that declares this name, as a line range; null when it is not a local name.
  function declaredIn(id) {
    const symbol = ts.isShorthandPropertyAssignment(id.parent) ? checker.getShorthandAssignmentValueSymbol(id.parent) : checker.getSymbolAtLocation(id);
    let up = symbol && symbol.declarations && symbol.declarations[0];
    if (!up) return null;
    if (ts.isFunctionDeclaration(up)) up = up.parent;
    while (up && !ts.isFunctionLike(up)) up = up.parent;
    return up ? rangeOf(up) : null;
  }

  const isStored = (node) => (ts.isBinaryExpression(node.parent) && node.parent.left === node && ASSIGNS.has(node.parent.operatorToken.kind))
    || (ts.isVariableDeclaration(node.parent) && node.parent.name === node) || ts.isBindingElement(node.parent) || ts.isParameter(node.parent);

  function addName(node, word, root, base, statement) {
    const declared = declaredIn(root);
    if (!declared) return;
    const [line, start] = place(word.getStart());
    const called = ts.isCallExpression(node.parent) && node.parent.expression === node;
    names.push([line, start, start + word.text.length, node.getText().replace(/\?\./g, ".").replace(/\s+/g, ""), base, (isStored(node) ? 1 : 0) + (called ? 2 : 0), statement, ...declared]);
  }

  function walk(node, statement) {
    if (ts.isTypeNode(node) || ts.isTypeParameterDeclaration(node) || ts.isInterfaceDeclaration(node) || ts.isTypeAliasDeclaration(node) || ts.isImportDeclaration(node)) return;
    if (ts.isFunctionLike(node) && node.body) functions.push([...rangeOf(node), nameOf(node)]);
    if (ts.isStatement(node) && !ts.isBlock(node) && !ts.isFunctionDeclaration(node)) {
      const [first, end] = rangeOf(node);
      const body = node.thenStatement || node.statement || node.tryBlock;
      const loop = ts.isIterationStatement(node, false);
      const stores = [];
      (function collect(inner) { if (ts.isIdentifier(inner) && isStored(inner)) stores.push(inner.text); if (inner !== body && !ts.isFunctionLike(inner)) ts.forEachChild(inner, collect); })(node);
      statements.push([first, body ? lineOf(body.getStart()) : end, loop ? rangeOf(body) : null, ts.isReturnStatement(node) ? place(node.getStart())[1] : -1, stores]);
      statement = statements.length - 1;
    }
    if (ts.isPropertyAccessExpression(node)) {
      let root = node.expression;
      while (ts.isPropertyAccessExpression(root)) root = root.expression;
      if (ts.isIdentifier(root)) addName(node, node.name, root, node.expression.getText().replace(/\?\./g, ".").replace(/\s+/g, ""), statement);
      return walk(node.expression, statement);
    }
    if (ts.isIdentifier(node)) {
      const parent = node.parent;
      const isKey = (ts.isPropertyAssignment(parent) && parent.name === node) || (ts.isBindingElement(parent) && parent.propertyName === node) || ts.isJsxAttribute(parent)
        || ts.isJsxOpeningLikeElement(parent) || ts.isJsxClosingElement(parent) || (ts.isFunctionLike(parent) && parent.name === node);
      if (!isKey) addName(node, node, node, "", statement);
      return;
    }
    ts.forEachChild(node, (child) => walk(child, statement));
  }
  walk(source, -1);
  return { functions, statements, names };
}

const files = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(Object.fromEntries(Object.entries(files).map(([file, text]) => [file, factsOf(file, text)]))));
