"""The puzzle page's data: what each name in the code means, and how the run moved between steps.

build.py calls bundle() once its walkthroughs are anchored. The page itself is assets/template.html.
"""

import ast
import html
import itertools
import json
import re
import subprocess
from pathlib import Path

FACTS_TS = Path(__file__).with_name("facts_ts.cjs")
LONGEST_VALUE = 20_000
HOME = str(Path.home())


def python_facts(source):
    """What the names in a Python file mean, for the popups.

    functions:  [start, end, name]
    statements: [first line, last line of its header, [body start, body end] of a loop or None,
                 column of `return` or -1, the names it assigns]
    names:      [line, start, end, text, text before the last dot, 1 stored + 2 called,
                 its statement, start and end line of the function that declares it]
    """
    lines = source.splitlines()
    functions, statements, names = [], [], []
    function_types = (ast.FunctionDef, ast.AsyncFunctionDef)

    def column(line, offset):
        return len(lines[line - 1].encode()[:offset].decode())

    def local_names(function):
        arguments = function.args
        found = {
            a.arg
            for a in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
        }
        found |= {a.arg for a in (arguments.vararg, arguments.kwarg) if a}
        pending = list(function.body)
        while pending:
            node = pending.pop()
            if isinstance(node, (*function_types, ast.ClassDef)):
                found.add(node.name)
                continue
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                found.add(node.id)
            pending += ast.iter_child_nodes(node)
        return found

    def walk(node, statement, scopes, bound, called):
        if isinstance(node, function_types):
            start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            functions.append([start, node.end_lineno, node.name])
            inner = [*scopes, (local_names(node), start, node.end_lineno)]
            for child in node.body:
                walk(child, -1, inner, bound, False)
            return
        if isinstance(node, ast.stmt) and not isinstance(node, ast.ClassDef):
            body = getattr(node, "body", None)
            loop = isinstance(node, (ast.For, ast.AsyncFor))
            stores = {
                ast.unparse(n)
                for n in ast.walk(node)
                if isinstance(getattr(n, "ctx", None), ast.Store)
            }
            statements.append(
                [
                    node.lineno,
                    max(body[0].lineno - 1 if body else node.end_lineno, node.lineno),
                    [body[0].lineno, body[-1].end_lineno] if loop else None,
                    column(node.lineno, node.col_offset)
                    if isinstance(node, ast.Return)
                    else -1,
                    sorted(stores),
                ]
            )
            statement = len(statements) - 1
        if isinstance(
            node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
        ):
            targets = [t for g in node.generators for t in ast.walk(g.target)]
            bound = bound | {t.id for t in targets if isinstance(t, ast.Name)}
        if isinstance(node, (ast.Name, ast.Attribute)):
            root = node
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(root, ast.Name) and root.id not in bound:
                home = next((s for s in reversed(scopes) if root.id in s[0]), None)
                end, text = node.end_col_offset, ast.unparse(node)
                dotted = isinstance(node, ast.Attribute)
                start = end - len(node.attr.encode()) if dotted else node.col_offset
                at = node.end_lineno
                stored = isinstance(node.ctx, ast.Store)
                names.append(
                    [at, column(at, start), column(at, end), text, ast.unparse(node.value) if dotted else "",
                     stored + 2 * called, statement, *(home[1:] if home else (0, 0))]
                )  # fmt: skip
        for child in ast.iter_child_nodes(node):
            walk(
                child,
                statement,
                scopes,
                bound,
                isinstance(node, ast.Call) and child is node.func,
            )

    walk(ast.parse(source), -1, [], frozenset(), False)
    return {"functions": functions, "statements": statements, "names": names}


def all_facts(sources, root):
    """Facts for every source file; JS and TS files go through the project's own `typescript`."""
    plain = {
        path: "\n".join(html.unescape(re.sub(r"<[^>]+>", "", line)) for line in lines)
        for path, lines in sources.items()
    }
    python = {
        path: python_facts(text) for path, text in plain.items() if path.endswith(".py")
    }
    typescript = {
        path: text for path, text in plain.items() if not path.endswith(".py")
    }
    if not typescript:
        return python
    answer = subprocess.run(
        ["node", FACTS_TS, root],
        input=json.dumps(typescript),
        capture_output=True,
        text=True,
        check=True,
    )
    return python | json.loads(answer.stdout)


def closing(text, opening):
    """The index just after the bracket that closes the one at `opening`, quotes skipped."""
    depth, quote, i = 0, "", opening
    while i < len(text):
        character = text[i]
        if quote:
            if character == "\\":
                i += 1
            elif character == quote:
                quote = ""
        elif character in "'\"`":
            quote = character
        elif character in "([{":
            depth += 1
        elif character in ")]}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return len(text)


def readable(text):
    """A recorded value without React's own bookkeeping, which hides the data by its size."""
    text = text.replace(
        HOME, "~"
    )  # stack traces inside values name the user's home folder
    if text.startswith("[Function: mockConstructor] {"):
        return "[Function: mockConstructor] (a fake function from the test)"
    inner_parts = re.compile(
        r"\n? *(?:'__reactFiber\$\w+'|_owner): (?:<ref \*\d+> )?FiberNode (\{)"
    )
    while found := inner_parts.search(text):
        end = closing(text, found.start(1))
        text = text[: found.start()] + text[end + text[end : end + 1].count(",") :]
    if len(text) > LONGEST_VALUE:
        text = (
            text[:LONGEST_VALUE]
            + f"\n… ({len(text) - LONGEST_VALUE} more characters in texts.json)"
        )
    return text


def brief(text):
    """A recorded value in a few characters: "EnvService(a=1, ...long...)" -> "EnvService(…)"."""
    flat = re.sub(r"\s+", " ", re.sub(r"^<ref \*\d+> ", "", text))
    if len(flat) <= 34:
        return flat
    if re.fullmatch(r"'\S+'", flat):  # an id: its end tells it from the others
        return flat[:12] + "…" + flat[-6:]
    opening = re.match(r"[\w.]* ?([\[({])", flat)
    if opening:
        return opening.group() + "…" + {"[": "]", "(": ")", "{": "}"}[opening.group(1)]
    return flat[:30] + "…"


def unpack(data, run):
    """The recorded events as dicts, in the order they ran."""
    events, packed, i = [], run["steps"], 0
    while i < len(packed):
        pairs = packed[i + 4 : i + 4 + 2 * packed[i + 3]]
        changed = {
            data["texts"][name]: None if value == -1 else data["texts"][value]
            for name, value in zip(pairs[::2], pairs[1::2], strict=True)
        }
        kind = data["step_kinds"][packed[i + 2]]
        events.append(
            {
                "frame": packed[i],
                "line": packed[i + 1],
                "kind": kind,
                "changed": changed,
            }
        )
        i += 4 + len(pairs)
    return events


def add_waiting_lines(data, run, facts):
    """Give each frame `waits`: the line of its caller that made the call.

    A call written over many lines is recorded at the argument that ran last, so the line
    that names the called function is used when the same statement has one.
    """
    frames, last, seen = run["frames"], {}, set()
    for event in unpack(data, run):
        frame = frames[event["frame"]]
        if event["frame"] not in seen and frame["parent"] != -1:
            caller = frames[frame["parent"]]
            line = last[frame["parent"]]
            lines = data["sources"][caller["path"]]
            around = [
                s for s in facts[caller["path"]]["statements"] if s[0] <= line <= s[1]
            ]
            first = max((s[0] for s in around), default=line)
            naming = [
                n
                for n in range(line, first - 1, -1)
                if re.search(rf"\b{re.escape(frame['name'])}\b", lines[n - 1])
            ]
            frame["waits"] = naming[0] if naming else line
        seen.add(event["frame"])
        if event["kind"] in ("line", "call"):
            last[event["frame"]] = event["line"]


def call_moves(data, run, steps):
    """How the run moved between steps, read from the recorded call stack.

    Per step: `callers` (the shown steps it runs inside, with the line each one waits on), and
    the move that led to it: `done` (what finished), `back` (where the run returned to) and
    `into` (what was then called).
    """
    frames, events = run["frames"], unpack(data, run)
    frame_of = [events[step["anchor"]]["frame"] for step in steps]
    step_of = {frame: index for index, frame in reversed(list(enumerate(frame_of)))}

    def stack(frame):
        found = []
        while frame != -1:
            found.append(frame)
            frame = frames[frame]["parent"]
        return found[::-1]

    def called(frame):
        return next(
            i
            for i, e in enumerate(events)
            if e["frame"] == frame and e["kind"] == "call"
        )

    def name(frame):
        return frames[frame]["name"]

    moves = []
    for index, frame in enumerate(frame_of):
        here, before = stack(frame), stack(frame_of[index - 1]) if index else []
        callers = []
        for outer, inner in itertools.pairwise(here):
            # A caller that the story shows only later is not "earlier code" yet.
            if outer in step_of and step_of[outer] < index:
                callers.append({"step": step_of[outer], "line": frames[inner]["waits"]})
        shared = len([1 for a, b in zip(here, before, strict=False) if a == b])
        move = {
            "name": name(frame),
            "callers": callers,
            "done": None,
            "back": None,
            "into": None,
        }
        if len(before) > shared:
            ends = [
                e for e in events if e["frame"] == before[-1] and e["kind"] == "return"
            ]
            gave = ends[-1]["changed"].get("(return value)") if ends else None
            gave = brief(gave) if gave and gave not in ("undefined", "None") else "…"
            move["done"] = {
                "name": name(before[-1]),
                "gave": None if "…" in gave else gave,
            }
            if shared:
                outer = here[shared - 1]
                move["back"] = {"name": name(outer), "step": step_of.get(outer)}
        if len(here) > shared:
            args = events[called(frame)]["changed"].items()
            move["into"] = {
                "args": [
                    [key, brief(value)]
                    for key, value in args
                    if not key.startswith(("self", "cls"))
                ],
                "through": [
                    {"name": name(hidden), "step": step_of.get(hidden)}
                    for hidden in here[shared:-1]
                ],
                "start": shared == 0,
            }
        moves.append(move)
    return moves


def function_of(frame, functions):
    """The frame's name and its function's true lines; a web recording's last line can be off."""
    starts = [f for f in functions if f[0] == frame["start"]]
    nearest = min(abs(f[1] - frame["end"]) for f in starts)
    start, end = next(
        (f[0], f[1]) for f in starts if abs(f[1] - frame["end"]) == nearest
    )
    name = frame["function"].split(".")[-1]
    if name.startswith("("):
        same = {f[2] for f in starts if f[1] == end}
        name = same.pop() if len(same) == 1 else "callback"
    return {"name": name, "start": start, "end": end}


def bundle(data, root, commit):
    """The page's data from build.py's `_page_data`, with every text still whole."""
    data["texts"] = [readable(text) for text in data["texts"]]
    facts = all_facts(data["sources"], root)
    runs = []
    for run in data["workflows"]:
        for frame in run["frames"]:
            frame |= function_of(frame, facts[frame["path"]]["functions"])
        add_waiting_lines(data, run, facts)
        steps = [
            step | {"chapter": n}
            for n, c in enumerate(run["chapters"])
            for step in c["steps"]
        ]
        kept = (
            "path",
            "from",
            "to",
            "anchor",
            "chapter",
            "title",
            "gist",
            "where",
            "what",
            "why",
            "run",
            "label",
            "key",
            "gave",
        )
        story = []
        for step, move in zip(steps, call_moves(data, run, steps), strict=True):
            results = [
                pair for pair in step["values"] if "()" in data["texts"][pair[0]]
            ]
            story.append({k: step[k] for k in kept} | {"results": results} | move)
        kept = ("title", "summary", "fakes", "entry", "exit", "frames", "steps")
        runs.append(
            {k: run[k] for k in kept}
            | {
                "exact": run["exact_values"],
                "chapters": [c["title"] for c in run["chapters"]],
                "story": story,
            }
        )
    page = {
        "commit": commit,
        "kinds": data["step_kinds"],
        "texts": data["texts"],
        "sources": data["sources"],
    }
    return page | {"facts": facts, "runs": runs}
