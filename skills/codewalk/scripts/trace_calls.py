# /// script
# requires-python = ">=3.11"
# ///
"""Trace what an entry point calls, with the language servers an editor uses.

Reading code and grep miss calls through methods, re-exports and repeated names. A language
server resolves each call to the definition it really reaches, as "Go to definition" does:
pyright for Python, typescript-language-server for JavaScript and TypeScript. Both run
through `npx`, so the only needs are Node 22+ and npm registry access on first use.

    uv run trace_calls.py --root <project> --entry src/jobs.py::JobRunner.run [--entry ...]

Example output. Each indented line is one call: the line in the parent's file that makes it,
then the definition it reaches and that definition's line:

    src/jobs.py::JobRunner.run  (line 40)
      44: src/queue.py::Queue.pop  (line 12)
        15: src/store.py::save  (line 8)
      47: src/queue.py::Queue.pop  (seen)

Left out on purpose: calls into libraries (`node_modules`, virtualenvs, the standard
library), because the trace follows the project's code only. Each function expands once. A
later call to it prints `(seen)`, so recursion and loops end. A function at the depth limit
prints `(depth limit)` without asking whether it calls anything.
"""

from __future__ import annotations

import argparse
import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

__all__ = ["main", "trace_entry"]

DEFAULT_DEPTH = 4
# typescript-language-server loads the whole project before its first answer
REQUEST_TIMEOUT_SECONDS = 180
OUTSIDE_PROJECT_DIRS = {
    "node_modules",
    ".venv",
    "venv",
    "site-packages",
    "dist",
    "build",
}
LANGUAGE_IDS = {
    ".py": "python",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "typescriptreact",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascriptreact",
}
SERVER_COMMANDS = {
    "pyright": ["npx", "-y", "-p", "pyright@1.1.414", "pyright-langserver", "--stdio"],
    "typescript": ["npx", "-y", "typescript-language-server@5.3.0", "--stdio"],
}
FALLBACK_TYPESCRIPT = "typescript@5"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Print the call tree of each entry point."
    )
    parser.add_argument("--root", required=True, help="the project root")
    parser.add_argument(
        "--entry",
        action="append",
        required=True,
        help="path::Symbol, e.g. src/a.py::Job.run",
    )
    parser.add_argument(
        "--depth", type=int, default=DEFAULT_DEPTH, help="calls deep to follow"
    )
    arguments = parser.parse_args(argv)
    root = Path(arguments.root).resolve()
    servers = ServerPool(root)
    try:
        for entry in arguments.entry:
            for line in trace_entry(servers, root, entry, arguments.depth):
                print(line)
            print()
    except EntryNotFound as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    finally:
        servers.close()
    return 0


class EntryNotFound(Exception):
    pass


def trace_entry(servers: ServerPool, root: Path, entry: str, depth: int) -> list[str]:
    """Return the printed call tree of one `path::Symbol` entry, one line per call."""
    path_text, _, symbol = entry.partition("::")
    path = (root / path_text).resolve()
    if not path.is_file() or not symbol:
        raise EntryNotFound(
            f"{entry}: give an existing file and a symbol, as path::Symbol"
        )
    server = servers.for_file(path)
    item = _call_hierarchy_item(server, path, symbol)
    if item is None:
        raise EntryNotFound(
            f"{entry}: no function or method named {symbol} in {path_text}"
        )
    lines = [f"{_label(server, root, item)}  {_definition_line(item)}"]
    seen = {_item_key(item)}
    _walk_calls(server, root, item, depth, 1, seen, lines)
    return lines


def _walk_calls(
    server: LanguageServer,
    root: Path,
    caller: dict,
    depth_left: int,
    indent: int,
    seen: set[tuple[str, int]],
    lines: list[str],
) -> None:
    """Append one line per project call `caller` makes, then walk each callee once.

    Example: `caller` is `Queue.pop`; the server says it calls `save` at line 15, so this
    appends `  15: src/store.py::save  (line 8)` and walks `save`.
    """
    for call in server.request("callHierarchy/outgoingCalls", {"item": caller}) or []:
        callee = call["to"]
        callee_path = _uri_to_path(callee["uri"])
        if not _is_project_file(root, callee_path):
            continue  # library code: the trace follows the project only
        call_line = call["fromRanges"][0]["start"]["line"] + 1
        prefix = "  " * indent + f"{call_line}: {_label(server, root, callee)}"
        key = _item_key(callee)
        if key in seen:
            lines.append(f"{prefix}  (seen)")
            continue
        seen.add(key)
        if depth_left <= 1:
            lines.append(f"{prefix}  {_definition_line(callee)}  (depth limit)")
            continue
        lines.append(f"{prefix}  {_definition_line(callee)}")
        _walk_calls(server, root, callee, depth_left - 1, indent + 1, seen, lines)


def _call_hierarchy_item(
    server: LanguageServer, path: Path, symbol: str
) -> dict | None:
    """Find `Class.method` in `path` and return the server's call-hierarchy item for it."""
    target = _find_symbol(server.document_symbols(path), symbol.split("."))
    if target is None:
        return None
    start = target["selectionRange"]["start"]
    items = server.request(
        "textDocument/prepareCallHierarchy",
        {"textDocument": {"uri": path.as_uri()}, "position": start},
    )
    return items[0] if items else None


def _find_symbol(symbols: list[dict], names: list[str]) -> dict | None:
    """Walk nested document symbols by name: `["Queue", "pop"]` finds method pop of Queue."""
    for symbol in symbols:
        if symbol["name"] != names[0]:
            continue
        if len(names) == 1:
            return symbol
        found = _find_symbol(symbol.get("children", []), names[1:])
        if found is not None:
            return found
    return None


def _label(server: LanguageServer, root: Path, item: dict) -> str:
    """`path::Container.name`, the citation form codemap uses, from the item's position."""
    path = _uri_to_path(item["uri"])
    position = item["selectionRange"]["start"]
    names = _enclosing_names(server.document_symbols(path), position) or [item["name"]]
    return f"{_relative(root, path)}::{'.'.join(names)}"


def _enclosing_names(symbols: list[dict], position: dict) -> list[str]:
    """Names of the nested symbols whose range holds `position`, outermost first."""
    for symbol in symbols:
        if not _range_holds(symbol["range"], position):
            continue
        inner = _enclosing_names(symbol.get("children", []), position)
        return [symbol["name"], *inner]
    return []


def _range_holds(text_range: dict, position: dict) -> bool:
    start = (text_range["start"]["line"], text_range["start"]["character"])
    end = (text_range["end"]["line"], text_range["end"]["character"])
    return start <= (position["line"], position["character"]) <= end


def _definition_line(item: dict) -> str:
    return f"(line {item['selectionRange']['start']['line'] + 1})"


def _item_key(item: dict) -> tuple[str, int]:
    return item["uri"], item["selectionRange"]["start"]["line"]


def _is_project_file(root: Path, path: Path) -> bool:
    if not path.is_relative_to(root):
        return False
    return not OUTSIDE_PROJECT_DIRS.intersection(path.relative_to(root).parts)


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)


def _uri_to_path(uri: str) -> Path:
    return Path(unquote(urlparse(uri).path)).resolve()


class ServerPool:
    """One running language server per language, started on first use."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.servers: dict[str, LanguageServer] = {}

    def for_file(self, path: Path) -> LanguageServer:
        language_id = LANGUAGE_IDS.get(path.suffix)
        if language_id is None:
            raise EntryNotFound(
                f"{path}: trace reads Python, JavaScript and TypeScript only"
            )
        name = "pyright" if language_id == "python" else "typescript"
        if name not in self.servers:
            options = {}
            if name == "typescript":
                options = {"tsserver": {"fallbackPath": _fallback_tsserver_path()}}
            self.servers[name] = LanguageServer(
                SERVER_COMMANDS[name], self.root, options
            )
        return self.servers[name]

    def close(self) -> None:
        for server in self.servers.values():
            server.close()


def _fallback_tsserver_path() -> str:
    """tsserver.js from npm, used only when the project has no `typescript` installed.

    Example: npx puts `tsc` at `.../_npx/5abc/node_modules/.bin/tsc`, a link to
    `.../node_modules/typescript/bin/tsc`, so tsserver is `.../typescript/lib/tsserver.js`.
    """
    found = subprocess.run(
        ["npx", "-y", "-p", FALLBACK_TYPESCRIPT, "-c", "command -v tsc"],
        capture_output=True,
        text=True,
        check=True,
    )
    typescript_dir = Path(found.stdout.strip()).resolve().parent.parent
    return str(typescript_dir / "lib" / "tsserver.js")


class LanguageServer:
    """A language server process spoken to in JSON-RPC over stdin and stdout (LSP).

    Example exchange: `request("textDocument/documentSymbol", {...})` writes
    `Content-Length: 97\\r\\n\\r\\n{"jsonrpc":"2.0","id":3,"method":...}` and returns the
    `result` of the reply with id 3. Requests the server sends us get a null answer.
    """

    def __init__(
        self, command: list[str], root: Path, initialization_options: dict
    ) -> None:
        self.process = subprocess.Popen(
            command,
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.replies: queue.Queue[dict] = queue.Queue()
        self.next_id = 0
        self.send_lock = (
            threading.Lock()
        )  # the reader thread also answers server requests
        self.opened: set[Path] = set()
        self.symbols: dict[Path, list[dict]] = {}
        threading.Thread(target=self._read_messages, daemon=True).start()
        self.request(
            "initialize",
            {
                "processId": None,
                "rootUri": root.as_uri(),
                "workspaceFolders": [{"uri": root.as_uri(), "name": root.name}],
                "initializationOptions": initialization_options,
                "capabilities": {
                    "textDocument": {
                        "callHierarchy": {},
                        "documentSymbol": {"hierarchicalDocumentSymbolSupport": True},
                    }
                },
            },
        )
        self._send({"jsonrpc": "2.0", "method": "initialized", "params": {}})

    def document_symbols(self, path: Path) -> list[dict]:
        if path not in self.symbols:
            self._open(path)
            reply = self.request(
                "textDocument/documentSymbol", {"textDocument": {"uri": path.as_uri()}}
            )
            self.symbols[path] = reply or []
        return self.symbols[path]

    def request(self, method: str, params: dict) -> Any:  # the server's JSON result
        if method.startswith("callHierarchy/"):
            self._open(_uri_to_path(params["item"]["uri"]))
        self.next_id += 1
        request_id = self.next_id
        self._send(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        )
        while True:
            reply = self.replies.get(timeout=REQUEST_TIMEOUT_SECONDS)
            if reply.get("id") != request_id:
                continue  # a late reply to a request that already timed out
            if "error" in reply:
                raise RuntimeError(f"{method}: {reply['error'].get('message')}")
            return reply.get("result")

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()

    def _open(self, path: Path) -> None:
        if path in self.opened:
            return
        self.opened.add(path)
        document = {
            "uri": path.as_uri(),
            "languageId": LANGUAGE_IDS.get(path.suffix, "plaintext"),
            "version": 1,
            "text": path.read_text(errors="replace"),
        }
        self._send(
            {
                "jsonrpc": "2.0",
                "method": "textDocument/didOpen",
                "params": {"textDocument": document},
            }
        )

    def _send(self, message: dict) -> None:
        body = json.dumps(message).encode()
        assert self.process.stdin is not None
        with self.send_lock:
            self.process.stdin.write(
                f"Content-Length: {len(body)}\r\n\r\n".encode() + body
            )
            self.process.stdin.flush()

    def _read_messages(self) -> None:
        """Queue each reply; answer each server request with null so the server goes on."""
        stream = self.process.stdout
        assert stream is not None
        while True:
            length = 0
            while (header := stream.readline()) not in (b"\r\n", b""):
                if header.lower().startswith(b"content-length:"):
                    length = int(header.split(b":")[1])
            if header == b"":
                return
            message = json.loads(stream.read(length))
            if "method" not in message:
                self.replies.put(message)
            elif "id" in message:
                self._answer_server_request(message)

    def _answer_server_request(self, message: dict) -> None:
        result = None
        if message["method"] == "workspace/configuration":
            result = [None] * len(message["params"]["items"])
        self._send({"jsonrpc": "2.0", "id": message["id"], "result": result})


if __name__ == "__main__":
    raise SystemExit(main())
