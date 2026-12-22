#!/usr/bin/env python3
"""who-sees-it: when this fails, who sees it?"""
import argparse
import ast
import bisect
import contextlib
import io
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tokenize
from collections import namedtuple

Handler = namedtuple("Handler", "line head why reason")      # reason: None when nobody gave one
Found = namedtuple("Found", "path handler")
Changes = namedtuple("Changes", "found unread read")         # unread: files it could not read, read: how many it did

# A reason has to be a sentence: which screen, log or person shows the failure, or why nobody needs to know.
REASON = re.compile(r"\b((?i:seen|quiet)):\s*(\S+(?:\s+\S+){2,})")
NO_REASON = re.compile(r"\s*(noqa|type: ?ignore|pylint|pragma|nosec|mypy|pyright|ruff|fmt|isort|eslint|@ts-|ts-|prettier|istanbul|c8|biome|todo|fixme|xxx|hack)\b", re.I)

# `except KeyError: return None` says itself what was expected. These are only asked about with --strict.
NARROW = {
    "AttributeError", "CancelledError", "EOFError", "Empty", "FileExistsError", "FileNotFoundError", "Full",
    "GeneratorExit", "ImportError", "IndexError", "JSONDecodeError", "KeyError", "KeyboardInterrupt", "LookupError",
    "ModuleNotFoundError", "NameError", "NotImplementedError", "ProcessLookupError", "StopAsyncIteration",
    "StopIteration", "TypeError", "UnicodeDecodeError", "UnicodeEncodeError", "UnicodeError", "ValueError",
    "ZeroDivisionError",
}
NARROW_ENDINGS = ("NotFound", "NotFoundError", "DoesNotExist")
COMMENT_STARTS = ("#", "//", "/*", "*")

# What was to be closed or deleted may be gone already. Nobody is told, and nobody needs to be.
CLEAN_UP = {"abort", "aclose", "cancel", "cleanup", "close", "destroy", "disconnect", "kill", "release", "remove", "rmdir", "rmtree",
            "shutdown", "stop", "terminate", "unlink", "unsubscribe", "wait_closed"}

QUIET_LEVELS = {"debug": "a debug line", "info": "an info line"}
SEEN_LEVELS = {"warning": "a warning line", "warn": "a warning line", "error": "an error line",
               "exception": "an error line", "critical": "a critical line", "fatal": "a critical line"}


# ---------------------------------------------------------------- Python

def python_handlers(text, new=None, strict=False, comments=False):
    """The error handlers in this Python file that hide the failure, in the order of the file.
    new: only those with one of these line numbers in them. strict: narrow errors, clean-up and log lines are asked about too.
    comments: any comment of four words or more is taken for a reason."""
    lines, notes, found, tree = text.split("\n"), _comments(text), [], ast.parse(text)
    around = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            errors, last, why, tried = node.type, node.end_lineno, _quiet(node.body, strict), around[node].body
            if why == "does nothing" and isinstance(_next_step(around[node], around), ast.Raise):
                continue                                       # it is raised one step later
        elif isinstance(node, (ast.With, ast.AsyncWith)) and _suppress(node):
            errors, last, why, tried = _suppress(node), max(node.lineno, node.body[0].lineno - 1), "suppress() drops it", node.body
        else:
            continue
        if why is None or not strict and (_narrow(errors) or all(_cleans_up(step) for step in tried)):
            continue
        if new is None or not new.isdisjoint(range(node.lineno, last + 1)):
            under = [last + 1] if _indent(lines, last + 1) > node.col_offset else []
            above = around[node].lineno - 1 if comments and isinstance(node, ast.ExceptHandler) else 0
            reason = _reason(node.lineno, last, lines, notes, comments, under, above)
            if comments and not reason:
                reason = _docstring_says(node, around)
            head = lines[node.lineno - 1].replace(notes.get(node.lineno, "\0"), "").strip()
            found.append(Handler(node.lineno, head, why, reason))
    return sorted(found, key=lambda h: h.line)


def _next_step(node, around):
    """The step after this one in the same block, or None."""
    for name in ("body", "orelse", "finalbody"):
        block = getattr(around.get(node), name, None)
        if isinstance(block, list) and node in block[:-1]:
            return block[block.index(node) + 1]
    return None


def _cleans_up(step):
    call = step.value if isinstance(step, ast.Expr) else None
    call = call.value if isinstance(call, ast.Await) else call
    return isinstance(call, ast.Call) and _name(call.func) in CLEAN_UP


def _docstring_says(node, around):
    """The sentence in the docstring of the function that names what comes back, for example "Returns None when ..."."""
    back = {ast.unparse(s.value) if s.value else "None" for s in getattr(node, "body", ()) if isinstance(s, ast.Return)}
    while node is not None and not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        node = around.get(node)
    for sentence in re.split(r"(?<=[.!?])\s+|\n\s*\n", (node and ast.get_docstring(node)) or ""):
        if back & set(re.findall(r"\w+", sentence)) and len(sentence.split()) > 3:
            return '"%s"' % " ".join(sentence.split())
    return None


def _comments(text):
    """{line number: the comment on it}"""
    return {t.start[0]: t.string for t in tokenize.generate_tokens(io.StringIO(text).readline)
            if t.type == tokenize.COMMENT}


def _indent(lines, n):
    """How far line n is indented when it is a comment and nothing else, else -1."""
    line = lines[n - 1] if 0 < n <= len(lines) else ""
    return len(line) - len(line.lstrip()) if line.lstrip().startswith(COMMENT_STARTS) else -1


def _reason(first, last, lines, notes, any_comment=False, under=(), above=0):
    """The reason given on the handler's own lines, on a comment line right above it, on a line in `under`, or on the comment lines that end at `above`."""
    over = [first - 1] if _indent(lines, first - 1) >= 0 else []
    while _indent(lines, above) >= 0:
        over.insert(0, above)
        above -= 1
    given = [notes[n] for n in [*over, *range(first, last + 1), *under] if n in notes]
    for note in given:
        m = REASON.search(note)
        if m:
            return "%s: %s" % (m.group(1).lower(), m.group(2).replace("*/", "").strip())
    said = [re.sub(r"^\s*(#+|//+|/\*+|\*)|\*/\s*$", "", note) for note in given]
    said = " ".join(" ".join(s for s in said if not NO_REASON.match(s)).split())
    return '"%s"' % said if any_comment and len(said.split()) > 3 else None


def _suppress(node):
    """What `with suppress(...)` drops, as one tuple, or None when this is another `with`."""
    for item in node.items:
        call = item.context_expr
        if isinstance(call, ast.Call) and _name(call.func) == "suppress":
            return ast.Tuple(elts=call.args)
    return None


def _name(node):
    """The last part of a dotted name: queue.Empty -> Empty."""
    return getattr(node, "attr", None) or getattr(node, "id", "")


def _narrow(errors):
    if errors is None:
        return False
    names = [_name(e) for e in (errors.elts if isinstance(errors, ast.Tuple) else [errors])]
    return all(n in NARROW or n.endswith(NARROW_ENDINGS) for n in names)


def _quiet(steps, strict):
    """What these steps do, in words, when none of them tells anybody anything. None as soon as one of them might."""
    said = []
    for step in steps:
        what = _quiet_step(step, strict)
        if what is None:
            return None
        said += [what] if what else []
    return ", ".join(said) or "does nothing"


def _quiet_step(step, strict):
    if isinstance(step, ast.Pass) or (isinstance(step, ast.Expr) and isinstance(step.value, ast.Constant)):
        return ""
    if isinstance(step, ast.Continue):
        return "skips to the next one"
    if isinstance(step, ast.Break):
        return "stops the loop"
    if isinstance(step, ast.Return) and _nothing(step.value):
        return "returns " + (ast.unparse(step.value) if step.value else "None")
    if isinstance(step, ast.Assign) and _nothing(step.value) and all(isinstance(t, ast.Name) for t in step.targets):
        return "sets %s to %s" % (step.targets[0].id, ast.unparse(step.value))
    if isinstance(step, ast.If):
        what = _quiet(step.body + step.orelse, strict)
        return "" if what == "does nothing" else what
    if isinstance(step, ast.Expr) and isinstance(step.value, ast.Call):
        return _quiet_log(step.value.func, strict)
    return None


def _nothing(value):
    """A value that tells the caller nothing about a failure: None, True, 0, '', [], dict(), (None, [])."""
    if value is None:
        return True
    if isinstance(value, ast.UnaryOp):
        return _nothing(value.operand)
    if isinstance(value, ast.Constant):
        return not (isinstance(value.value, (str, bytes)) and value.value)
    if isinstance(value, (ast.List, ast.Set, ast.Tuple)):
        return all(_nothing(e) for e in value.elts)
    if isinstance(value, ast.Dict):
        return not value.keys
    return isinstance(value, ast.Call) and _name(value.func) in ("dict", "list", "set", "tuple") and not (
        value.args or value.keywords)


def _quiet_log(func, strict):
    """A log line nobody is woken by. A warning or worse counts as seen, and so does print; with --strict nothing does."""
    if isinstance(func, ast.Name) and func.id == "print":
        return "prints a line" if strict else None
    if isinstance(func, ast.Attribute) and "log" in _name(func.value).lower():
        level = QUIET_LEVELS.get(func.attr) or (strict and SEEN_LEVELS.get(func.attr))
        return "writes " + level if level else None
    return None


# ---------------------------------------------------------------- JavaScript and TypeScript

ARGS = r"\((?:[^()]|\([^()]*\))*\)"                          # (e), (e: Error), (a = f(b))
VALUE = r"null|undefined|true|false|-?\d+(?:\.\d+)?|''|\"\"|``|\[\s*\]|\{\s*\}|void 0"
CATCH = re.compile(r"(?<![.\w$])catch\s*(?:%s\s*)?\{" % ARGS)
PROMISE = re.compile(r"\.\s*catch\s*\(")
ARROW = re.compile(r"\s*(?:async\s*)?(?:%s(?:\s*:[^={]+)?|[\w$]+)\s*=>\s*" % ARGS)
FUNCTION = re.compile(r"\s*(?:async\s+)?function\b[^(]*%s(?:\s*:[^{]+)?\s*" % ARGS)
NOOP = re.compile(r"\s*(?:[\w$]+\.)*noop\s*,?\s*$")
END = r"[ \t]*(?=[;\n]|$)"
RETURN = re.compile(r"return(?![\w$])[ \t]*(%s)?" % VALUE + END)
LEAVE = re.compile(r"(continue|break)\b[^;\n]*")
SET = re.compile(r"([\w$]+)\s*=\s*(%s)" % VALUE + END)
CONSOLE = re.compile(r"(?:window\.)?console\.(\w+)\s*\(")
QUIET_CONSOLE = dict(QUIET_LEVELS, log="a log line", trace="a debug line", dir="a log line")
READS = {"URL", "URLSearchParams", "RegExp", "parse", "decodeURI", "decodeURIComponent", "atob", "BigInt"}
TEXT_ONLY = {"String", "Number", "Boolean", "endsWith", "includes", "replace", "slice", "split", "startsWith", "test", "toLowerCase", "trim"}
REGEX_AFTER = re.compile(r"(?:^|[(,=:\[!&|?{;+\-*%~^]|=>|\b(?:return|typeof|case|in|of|void|throw|new|else|do|await|yield))\s*$")


def script_handlers(text, new=None, strict=False, comments=False):
    """The same for a JavaScript or TypeScript file: catch blocks, and what is given to .catch() of a promise."""
    code, notes, starts = _code_only(text)
    lines, found = text.split("\n"), []
    for m in [*CATCH.finditer(code), *PROMISE.finditer(code)]:
        if not strict and _nothing_to_tell(code[:m.start()], m.re is PROMISE):
            continue
        end = _closing(code, m.end() - 1)
        inside = code[m.end():end]
        why = _quiet_script(inside, strict) if code[m.end() - 1] == "{" else _quiet_function(inside, strict)
        first, last = bisect.bisect_right(starts, m.start()), bisect.bisect_right(starts, end)
        if why and (new is None or not new.isdisjoint(range(first, last + 1))):
            head = " ".join(code[m.start():end + 1].split("\n")[0].split())
            found.append(Handler(first, head, why, _reason(first, last, lines, notes, comments)))
    return sorted(found, key=lambda h: h.line)


def _nothing_to_tell(before, promise):
    """What failed is only cleaning up, or only reading a text that may be wrong: JavaScript cannot say `catch (SyntaxError)`."""
    if promise:
        m = re.search(r"\.(\w+)\s*%s\s*$" % ARGS, before)
        return bool(m) and m.group(1) in CLEAN_UP
    before = before.rstrip()
    depth, at = 0, len(before)
    while at and (depth or at == len(before)):                 # back to where the try block opens
        at -= 1
        depth += (before[at] == "}") - (before[at] == "{")
    if not re.search(r"\btry\s*$", before[:at]):
        return False
    tried = before[at + 1:-1]
    calls = set(re.findall(r"([\w$]+)\s*\(", tried))
    steps = [s for s in re.split(r"[;\n]", tried) if s.strip()]
    return bool(calls & READS) and calls <= READS | TEXT_ONLY or bool(steps) and all(
        re.match(r"\s*(await\s+)?[\w$.?!]*?\b(%s)\s*\(" % "|".join(CLEAN_UP), s) for s in steps)


def _closing(code, at):
    """Where the bracket that opens at this place closes."""
    opens, depth = code[at], 0
    closes = {"{": "}", "(": ")"}[opens]
    for i in range(at, len(code)):
        depth += (code[i] == opens) - (code[i] == closes)
        if not depth:
            return i
    return len(code)


def _quiet_function(given, strict):
    """The same for what stands between the brackets of .catch( ): an arrow function, a function, or noop."""
    if NOOP.match(given):
        return "does nothing"
    m = ARROW.match(given) or FUNCTION.match(given)
    if not m:
        return None
    body = given[m.end():].rstrip(" \t\n,")
    if body.startswith("{"):
        return _quiet_script(body[1:_closing(body, 0)], strict)
    if body.startswith("(") and _closing(body, 0) == len(body) - 1:
        body = body[1:-1].strip()
    return _quiet_script(body if CONSOLE.match(body) else "return " + body, strict)


def _quiet_script(body, strict):
    """What this code does, in words, when none of it tells anybody anything. None as soon as one step might."""
    said, rest = [], body.strip()
    while rest:
        m = RETURN.match(rest) or LEAVE.match(rest) or SET.match(rest) or CONSOLE.match(rest)
        if not m:
            return None
        end = m.end()
        if m.re is RETURN:
            said.append("returns " + (m.group(1) or "undefined"))
        elif m.re is LEAVE:
            said.append("skips to the next one" if m.group(1) == "continue" else "stops the loop")
        elif m.re is SET:
            said.append("sets %s to %s" % m.groups())
        else:
            level = QUIET_CONSOLE.get(m.group(1)) or (strict and SEEN_LEVELS.get(m.group(1)))
            if not level:
                return None
            said.append("writes " + level)
            end = _closing(rest, end - 1) + 1
        rest = rest[end:].lstrip(" \t\n;")
    return ", ".join(said) or "does nothing"


def _code_only(text):
    """-> (the text with comments, strings and patterns blanked out, {line: the comments on it}, where each line starts)"""
    out, notes, starts = list(text), {}, [0] + [m.end() for m in re.finditer("\n", text)]
    i, depth, templates = 0, 0, []                             # templates: how deep the brackets were at each open ${

    def blank(a, b, fill="_"):
        for k in range(a, min(b, len(text))):
            if text[k] != "\n":
                out[k] = fill

    while i < len(text):
        c, two = text[i], text[i:i + 2]
        if two in ("//", "/*"):
            end = text.find("\n" if two == "//" else "*/", i + 2)
            end = len(text) if end < 0 else end + (0 if two == "//" else 2)
            for n, part in enumerate(text[i:end].split("\n"), bisect.bisect_right(starts, i)):
                notes[n] = notes.get(n, "") + part
            blank(i, end, " ")
            i = end
        elif c in "'\"":
            m = re.compile(r"(?:\\.|[^\\\n%s])*%s" % (c, c), re.S).match(text, i + 1)
            if m:                                              # otherwise an apostrophe in the text of a page
                blank(i + 1, m.end() - 1)
            i = m.end() if m else i + 1
        elif c == "/" and REGEX_AFTER.search("".join(out[max(0, i - 40):i])):
            m = re.compile(r"(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/").match(text, i + 1)
            if m:
                blank(i + 1, m.end() - 1)
            i = m.end() if m else i + 1
        elif c == "`" or (c == "}" and templates and depth == templates[-1]):
            if c == "}":
                templates.pop()
            m = re.compile(r"(?:\\.|\$(?!\{)|[^\\`$])*", re.S).match(text, i + 1)
            blank(i + 1, m.end())
            if text.startswith("${", m.end()):
                templates.append(depth)
                i = m.end() + 2
            else:
                i = m.end() + 1
        else:
            depth += (c == "{") - (c == "}")
            i += 1
    return "".join(out), notes, starts


# ---------------------------------------------------------------- what a change adds

SCRIPTS = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")
TESTS = re.compile(r"(^|/)(tests?|testing|__tests__|spec|e2e|fixtures?)/|(^|/)(test_[^/]*|conftest)\.py$|_test\.\w+$|\.(test|spec)\.\w+$")


class GitError(Exception):
    pass


def git(repo, *args):
    run = subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8", errors="replace")
    if run.returncode:
        raise GitError(run.stderr.strip() or "git %s failed" % args[0])
    return run.stdout


NOT_YOURS = re.compile(r"(^|/)(vendors?|third[_-]party|node_modules|bower_components|dist)/|\.min\.js$")
TEXTS = re.compile(r"(^|/)docs?/|\.(md|mdx|markdown|rst|adoc|txt|po|pot)$", re.I)


def changes(repo, base, tip="HEAD", strict=False, tests=False, comments=False):
    """The new handlers that hide a failure, between the point where tip left base and tip."""
    found, unread, read = [], [], 0
    for path, new in sorted(_added_lines(repo, base, tip).items()):
        if NOT_YOURS.search(path) or (TESTS.search(path) and not tests):
            continue
        look = python_handlers if path.endswith(".py") else script_handlers
        try:
            handlers = look(git(repo, "show", "%s:%s" % (tip, path)), new, strict, comments)
        except (SyntaxError, ValueError, RecursionError, tokenize.TokenError):
            unread.append(path)
            continue
        read += 1
        found += [Found(path, h) for h in handlers]
    return Changes(found, unread, read)


def _added_lines(repo, base, tip):
    """{path: the numbers of the lines that are new in tip}"""
    out, path, skip = {}, None, 0
    diff = git(repo, "-c", "core.quotepath=off", "diff", "-U0", "-M", "--no-color", "--no-ext-diff", "--diff-filter=AMR",
               "--src-prefix=a/", "--dst-prefix=b/", "%s...%s" % (base, tip), "--", "*.py", *("*" + s for s in SCRIPTS))
    for line in diff.split("\n"):
        if skip:                                               # the changed lines themselves, whatever they look like
            skip -= not line.startswith("\\")
        elif line.startswith("+++ b/"):
            path = line[6:].rstrip("\t")
        elif line.startswith("@@"):
            old, first, count = re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))?", line).groups()
            count = int(count or 1)
            out.setdefault(path, set()).update(range(int(first), int(first) + count))
            skip = int(old or 1) + count
    return out


# ---------------------------------------------------------------- a fix and its two tests

RED, STILL = "Red-without-fix", "Still-works"
FIX = r"([\w ./-]{1,30}: )?(bug ?fix|hot ?fix|fix(es|ed)?)\b(?!-)"
# For --prove. A file with such a name, or in such a folder, belongs to the tests: a test, a list of tests, or something only tests use.
A_TEST = re.compile(r"(?:(?:^|[^A-Za-z])(?:tests?|testdata|specs?|e2e|mocks?|fakes?|stubs?|fixtures?)|Tests?|Specs?|Mocks?|Fakes?|Stubs?)(?![a-z])"
                    r"|(?:(?:^|[^A-Za-z])checks?|Checks?)(?![a-z])[^/]*$")
# These say how a project is built, and often which tests there are.
BUILDS = re.compile(r"(^|/)([A-Z][^/.]*|makefile|CMakeLists\.txt|(package(-lock)?|composer|tsconfig[\w.-]*)\.json|pom\.xml|setup\.(py|cfg)|pyproject\.toml|(pytest|tox)\.ini|noxfile\.py"
                    r"|Cargo\.toml|go\.(mod|sum)|mix\.exs|Package\.swift|meson\.build|pubspec\.yaml|build\.(sbt|xml|zig)|\.[^/]+)$"
                    r"|\.(mk|am|cmake|gradle|gradle\.kts|bzl|bazel|lock|\w+proj|sln|props|targets|gemspec|cabal)$|[.-](config|conf|setup)\.\w+$")
DATA = re.compile(r"\.(json[5c]?|ya?ml|toml|ini|cfg|conf|properties|env|xml|svg|csv|tsv|txt|md|mdx|rst|adoc|po|pot|mo|strings|resx|xliff?|arb|ftl|list|dat|data|bin|db|sqlite3?"
                  r"|snap|golden|expected|out|log|key|pem|crt|png|jpe?g|gif|webp|ico|pdf|zip|gz|tar|wav|mp3|mp4|woff2?|ttf)$", re.I)
# What a test prints when it calls something that is not there, or cannot be built. Red then says nothing about the fault.
MISSING = re.compile("|".join((
    r"ImportError|ModuleNotFoundError|NameError|AttributeError: (module|type object|<|'(?!NoneType)\w+' object)|unexpected keyword argument|positional arguments? but|missing \d+ required"
    r"|fixture '\w+' not found|Cannot resolve keyword",                                               # Python
    r"Cannot find module|is not a (function|constructor)|is not defined|does not provide an export|has already been declared|error TS\d+",      # JavaScript, TypeScript
    r"LoadError|uninitialized constant|wrong number of arguments|unknown keyword|undefined (local variable|method)(?![^\n]* for nil)",      # Ruby
    r"[Uu]ndefined (function|subroutine|reference|symbol)|Call to undefined|Can't locate |command not found|: \d+: [\w.-]+: not found|is not recognized as an",      # Perl, PHP, shells
    r"undeclared|implicit declaration|was not declared|no member|no matching function|too (few|many) arguments|linker command failed|collect2: error"      # C, C++, Swift
    r"|multiple definition|redefinition of|[Rr]edeclar|duplicate (symbol|class|definition)|unrecognized selector|:\d+:\d+: (fatal )?error: ",
    r"cannot find (symbol|name|type|value|function|method|module|package|macro|trait|struct|crate|'|`)|[Uu]nresolved reference|cannot be applied to|: undefined: |not enough arguments",      # Java, Kotlin, Go, Rust
    r"No(SuchMethod|SuchField|ClassDefFound)Error|MissingMethodException|error\[E\d+\]|error CS\d+|value \w+ is not a member of|isn't defined for the",      # and C#, Scala, Dart
    r"not in scope|[Uu]nbound (value|variable|module)|attempt to call a nil|could not find function|UndefVarError|Unable to resolve symbol",      # Haskell, OCaml, Lua, R, Julia, Clojure
    r"unknown (identifier|function|variable|symbol)|[Nn]o such (function|method|variable|symbol|table|column)|could not compile|failed to compile|[Cc]ompilation (error|failed)|COMPILATION ERROR|[Bb]uild failed")))
NO_TEST = re.compile(r"\bRan 0 tests\b|\bno (matching )?tests? (cases? )?(were |was )?(ran|run|found|executed|to run|matches)|\b(running|executed) 0 tests\b|\bTests run: 0\b"
                     r"|\b0 (tests, |passed\b|passing\b|runs, |examples, )|\b(tests|pass) 0\b|\bTests:?\s+\d+ skipped(, \d+ total| \()", re.I)
A_TEST_RAN = re.compile(r"\bRan [1-9]|\b[1-9]\d* (passed|passing|runs|examples|assertions)\b|\bpass [1-9]|\bexecuted [1-9]|\bTests run: [1-9]|\b[1-9]\d* tests?, ", re.I)
WHY = re.compile(r"assert|expect|actual|panicked|error|exception|!=|left:|right:", re.I)
BROKEN = "who-sees-it broke this file on purpose (((\n"

Fix = namedtuple("Fix", "commit subject wrong unsure proof tests")      # wrong, unsure, proof: lines to print. tests: it changes a test file


class CannotRun(Exception):
    pass


def commits(repo, base, tip="HEAD"):
    return git(repo, "rev-list", "--reverse", "--no-merges", "%s..%s" % (base, tip)).split()


def fixes(repo, base, tip="HEAD", word=FIX, command=None, seconds=300, links=()):
    """-> (every fix between base and tip with what is known about its two tests, how many other commits there are)
    command: run the tests, with the fix and without it. links: what the copy needs besides what is in git."""
    out, others = [], 0
    for commit in commits(repo, base, tip):
        subject, _, body = git(repo, "show", "-s", "--format=%B", commit).partition("\n")
        if not re.match(word, subject, re.I):
            others += 1
        elif not all(TEXTS.search(p) for _, p in _touched(repo, commit) or [("M", "")]):
            named, wrong = _named(repo, commit, body)
            holds, unsure, proof = {path for path, _ in named.values()}, [], []
            if command and not wrong:
                wrong, unsure, proof = _prove(repo, commit, named, command, seconds, links)
            out.append(Fix(commit, subject, wrong, unsure, proof, any(p in holds or TESTS.search(p) for _, p in _touched(repo, commit))))
    return out, others


def _named(repo, commit, body):
    """-> ({RED: (file, name), STILL: (file, name)}, what is wrong with them)"""
    named, wrong = {}, []
    for what in (RED, STILL):
        m = re.search(r"^[ \t]*(?:[*-][ \t]+)?%s:[ \t]*(.+?)::(.+?)[ \t\r]*$" % what, body, re.M | re.I)
        if not m:
            wrong.append('no line "%s: path/to/test::name"' % what)
        elif not _is_there(repo, commit, *m.groups()):
            wrong.append("there is no %s::%s" % m.groups())
        else:
            named[what] = m.groups()
    if len(named) == 2 and named[RED] == named[STILL]:
        wrong.append("it names the same test twice: one has to see the fault, the other what the fix could have broken")
    return named, wrong


def _is_there(repo, commit, path, name):
    """The file is in this commit, and the name of the test is in the file (Class.test_x and test_x[case] as test_x)."""
    try:
        text = git(repo, "show", "%s:%s" % (commit, path))
    except GitError:
        return False
    last = re.split(r"::|\.", name)[-1].split("[")[0]
    return not name.startswith("-") and (name in text or bool(re.search(r"\b%s\b" % re.escape(last), text)))


def _touched(repo, commit):
    """[(A added, D deleted or M changed, path)] of this commit"""
    parts = git(repo, "show", "--format=", "--no-renames", "--name-status", "-z", commit).split("\0")
    return list(zip(parts[::2], parts[1::2]))


def _parts(repo, commit, holds):
    """-> (the code it changes, what else could turn a test red when it is taken out, files with a named test in them that may be code as well)
    A file that holds a named test is never taken out: the test would be red because it is gone. Neither are other tests."""
    code, data, rest, kept = [], [], [], []
    for how, path in _touched(repo, commit):
        a_test = TESTS.search(path) or A_TEST.search(path)
        if path in holds:
            kept += [] if a_test else [path]
        elif not TESTS.search(path):
            (rest if how == "A" or a_test or BUILDS.search(path) else data if DATA.search(path) else code).append(path)
    return (code, data + rest, kept) if code else (data, rest, kept)       # without code, the fix can only be in the data


def _prove(repo, commit, named, command, seconds, links):
    """Takes the fix out in a copy and looks whether its test notices. -> (what is wrong, what it cannot tell, what is proved)"""
    code, rest, kept = _parts(repo, commit, {path for path, _ in named.values()})
    if _words(command, named[RED]) == _words(command, named[STILL]):
        return _unsure("the command is the same for both tests. It needs {test}, or {file} and {name}")
    if not code + rest and kept:
        return _unsure("the fix and its test are in the same file (%s), so the fix cannot be taken out without the test" % kept[0])
    if not code + rest:
        return _unsure("it changes nothing but tests, so there is no fix to take out")
    with _copy(repo, commit, [*links, *_libraries(repo, code + rest + [path for path, _ in named.values()])]) as copy:
        return _judge(_Trial(repo, copy, command, seconds, _packages(copy, code + rest)), commit, named, code, rest, kept)


def _judge(trial, commit, named, code, rest, kept):
    """Red has to come from the old code and from nothing else, so only one thing is changed at a time."""
    red, still = ("%s::%s" % named[what] for what in (RED, STILL))
    for what, name in ((RED, red), (STILL, still)):
        failed, said = trial.run(named[what])
        if failed:
            return _unsure("%s is red even with the fix in. Either the fix does not work, or the test cannot run in a copy (see --link). It printed:%s" % (name, _end_of(said)))
        if failed is None:
            return _unsure("the command runs no test for %s. It printed:%s" % (name, _end_of(said)))
    if code:
        trial.put(code, commit + "~1")
        failed, said = trial.run(named[RED])
        if failed:
            return _red(trial, commit, named, code, rest, said)
        if failed is None:
            return _unsure("%s is not run at all without the change to %s" % (red, _some(code)))
    if rest:
        trial.put(rest, commit + "~1")
        if trial.run(named[RED])[0]:
            return _unsure("%s goes red only when %s before%s. If that is the fix, this proves it. If the test only needs it to run, it proves nothing" % (
                red, _some(rest) + (" is as it was" if len(rest) == 1 else " are as they were"), " too" if code else ""))
    if kept:
        return _unsure("%s stays green without the change to %s, but %s was left as it is, because the test is in it" % (red, _some(code + rest), kept[0]))
    trial.put(code or rest, None)                              # still green. Does it read the code, and is it run at all?
    reads = trial.run(named[RED])[0]
    trial.put(code or rest, commit + "~1")
    trial.put([named[RED][0]], None)
    if not trial.run(named[RED])[0]:
        return _unsure("%s is not run at all without the change to %s" % (red, _some(code + rest)))
    if not reads:
        return _unsure("%s stays green without the fix, but it does not read the changed files in the copy at all. "
                       "Either it tests something else, or it runs an installed or built version of your code" % red)
    return ["not proved: %s stays green without the fix" % red], [], []


def _red(trial, commit, named, code, rest, said):
    """The first test is red with the old code. This looks for every other reason it could have."""
    red, still = ("%s::%s" % named[what] for what in (RED, STILL))
    without = "without the change to %s" % _some(code)
    if MISSING.search(said):
        return _unsure("%s goes red %s, but perhaps only because something new is missing there, not because of the fault. It printed:%s" % (red, without, _end_of(said, MISSING)))
    if not said.strip():
        return _unsure("%s goes red %s, but it prints nothing, so nobody can see whether that is the fault" % (red, without))
    failed, also = trial.run(named[STILL])
    if failed and MISSING.search(also):
        return _unsure("%s cannot run %s. It printed:%s" % (still, without, _end_of(also, MISSING)))
    if failed and rest:
        trial.put(rest, commit + "~1")
        if not trial.run(named[STILL])[0]:
            return _unsure("%s goes red too when only %s as %s before. The old code may not work with the new %s. It printed:%s" % (
                still, _some(code) + (" is" if len(code) == 1 else " are"), "it was" if len(code) == 1 else "they were", _some(rest), _end_of(also)))
    if failed:
        return ["not proved: %s was red before the fix too, so it does not show that something still works" % still], [], []
    if failed is None:
        return _unsure("%s is not run at all %s" % (still, without))
    trial.put(code, commit)
    failed, again = trial.run(named[RED])
    if failed:
        return _unsure("%s stays red when the fix is back in, so something else turns it red, such as a file that an earlier run left behind. It printed:%s" % (red, _end_of(again)))
    which, idle = _which(trial, commit, named[RED], code)
    return [], [], ["proved: %s goes red without the change to %s%s, and %s stays green. Red looks like this:%s" % (
        red, _some(which), " (the change to %s makes no difference to it)" % _some(idle) if idle else "", still, _end_of(said, WHY, 0))]


def _which(trial, commit, test, code):
    """Takes out one changed file at a time, when there are only a few. -> (those that turn the test red, those that make no difference to it)"""
    if not 1 < len(code) < 5:
        return code, []
    red, idle = [], []
    for path in code:
        trial.put([path], commit + "~1")
        failed, said = trial.run(test)
        if failed is False:
            idle.append(path)
        elif failed and not MISSING.search(said):
            red.append(path)
        trial.put([path], commit)
    return (code, []) if len(idle) == len(code) else (red or [path for path in code if path not in idle], idle)       # all idle: only together they do it


def _unsure(why):
    return [], ["could not tell: " + why], []


def ran_nothing(said, command):
    """The exit code was 0. Was there a test, or has none of them this name?"""
    names = re.findall(r"^\s*\u2714 (.+?)(?: \([\d.]+ms\))?$", said, re.M)     # node --test counts the file itself when no test in it has the name
    if names and re.search(r"\{(name|test)\}", command) and all(re.search(r"\.[cm]?[jt]sx?$", name) for name in names):
        return True
    return bool(NO_TEST.search(said)) and not A_TEST_RAN.search(said)


def _some(paths, most=4):
    return ", ".join(paths[:most]) + (" and %d more" % (len(paths) - most) if len(paths) > most else "")


def _packages(copy, paths):
    """The folders in which Python finds the packages these files are in, such as backend/src."""
    out = set()
    for folder in {os.path.dirname(path) for path in paths if path.endswith(".py")}:
        inside = folder
        while inside and os.path.exists(os.path.join(copy, inside, "__init__.py")):
            inside = os.path.dirname(inside)
        if inside != folder:
            out.add(os.path.join(copy, inside))
    return sorted(out)


def _libraries(repo, paths):
    """Where installed JavaScript libraries may be: beside any package.json, and beside these files or in any folder above them."""
    folders = {os.path.dirname(p) for p in git(repo, "ls-files", "-z", "--", "package.json", "*/package.json").split("\0")}
    for path in paths:
        while path:
            path = os.path.dirname(path)
            folders.add(path)
    return [os.path.join(f, "node_modules") for f in sorted(folders)]


def _end_of(said, telling=WHY, last=5):
    """Of what a test printed: up to three lines that say why, and the last ones."""
    lines = [line for line in said.split("\n") if line.strip()]
    why = [n for n, line in enumerate(lines) if telling.search(line)][-3:]
    shown = sorted({*why, *range(max(0, len(lines) - (last or 0 if why else 3)), len(lines))})
    return "".join("\n      | " + lines[n][:150] for n in shown) or " nothing"


@contextlib.contextmanager
def _copy(repo, commit, links=()):
    """A second working folder at this commit, away from the one you work in, and gone afterward. Installed libraries are not in git, so it gets a link to them."""
    home = os.path.realpath(tempfile.mkdtemp(prefix="who-sees-it-"))
    copy = os.path.join(home, "copy")
    try:
        git(repo, *NO_HOOKS, "worktree", "add", "-q", "--detach", copy, commit)
        for path in [".venv", "venv", *links]:
            here, there = os.path.join(repo, path), os.path.join(copy, path)
            if os.path.exists(here) and not os.path.lexists(there) and os.path.isdir(os.path.dirname(there)):
                os.symlink(here, there)
        yield copy
    finally:
        shutil.rmtree(home, ignore_errors=True)                # takes the links away, never what they point to
        git(repo, "worktree", "prune")


NO_HOOKS = ("-c", "core.hooksPath=" + os.devnull)              # a hook that installs libraries after a checkout would do it through the links


def _words(command, test):
    """The words of the command for this test. There is no shell: a commit message cannot smuggle a command in."""
    words = {"{test}": "%s::%s" % test, "{file}": test[0], "{name}": test[1]}
    return [re.sub(r"\{(test|file|name)\}", lambda m: words[m.group(0)], a) for a in shlex.split(command)]


class _Trial:
    """The copy: files can be put back to how they were before the fix, and tests can run."""

    def __init__(self, repo, copy, command, seconds, packages):
        self.repo, self.copy, self.command, self.seconds, self.ran = repo, copy, command, seconds, 0
        self.packages = [os.path.join(copy, "src"), copy, *packages]

    def put(self, paths, version):
        """These files as they were in this version. One that was not there is taken away. No version: broken on purpose."""
        while int(time.time()) <= int(self.ran):               # build tools know a changed file by its time, some of them only to the second
            time.sleep(0.05)
        there = set(git(self.copy, "ls-tree", "-r", "-z", "--name-only", version, "--", *paths).split("\0")) & set(paths) if version else set()
        if there:
            git(self.copy, *NO_HOOKS, "--literal-pathspecs", "checkout", "-q", version, "--", *sorted(there))
        for path in set(paths) - there:
            full = os.path.join(self.copy, path)
            if os.path.lexists(full):
                os.remove(full)                                # a link itself, never the file it points to
            if not version:
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "w") as f:
                    f.write(BROKEN)

    def run(self, test):
        """Runs one test. -> (it failed, or None when the command ran no test at all; what it printed)"""
        args = _words(self.command, test)
        paths = [p.replace(self.repo, self.copy, 1) if p.startswith(self.repo) else p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",    # a kept .pyc could still hold the fix
                   PYTHONPATH=os.pathsep.join([*self.packages, *paths]))      # before a project that is installed in place
        try:
            test_run = subprocess.Popen(args, cwd=self.copy, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        encoding="utf-8", errors="replace", start_new_session=True)
        except OSError as e:
            raise CannotRun('cannot run "%s": %s%s' % (args[0], e.strerror, ". On this computer it may be called python3" if args[0] == "python" else ""))
        try:
            said = test_run.communicate(timeout=self.seconds)[0]
            return None if not test_run.returncode and ran_nothing(said, self.command) else test_run.returncode != 0, said
        except subprocess.TimeoutExpired:
            return True, "not finished after %d seconds" % self.seconds
        finally:
            _stop(test_run)
            self.ran = time.time()


def _stop(process):
    """With everything it started: without the fix, a test may run forever, or leave a server behind."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (AttributeError, OSError):                          # quiet: Windows has no process groups, and mostly there is nothing left to stop
        if process.poll() is None:
            process.kill()
    process.wait()
    process.stdout.close()


# ---------------------------------------------------------------- the command

HOW_TO_ANSWER = """Make the failure visible, or write in the handler who sees it, or why nobody needs to:
    seen: the status page says "sync failed"
    quiet: only the hint is missing, the button still works"""


def _many(n, thing, more=""):
    return "%d %s" % (n, thing if n == 1 else more or thing + "s")


def not_committed(repo, tests=False):
    """The changed files it would read if they were committed."""
    parts, out = git(repo, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all").split("\0"), []
    for path in sorted(p[3:] for p in parts if p):
        if path.endswith((".py",) + SCRIPTS) and not NOT_YOURS.search(path) and (tests or not TESTS.search(path)):
            out.append(path)
    return out


def show_waiting(waiting):
    """-> the exit code: 2 when there are files it has not read"""
    if waiting:
        print("who-sees-it: %s committed yet and %s not read: %s%s" % (
            _many(len(waiting), "changed file is not", "changed files are not"), "was" if len(waiting) == 1 else "were",
            ", ".join(waiting[:5]), ", ..." if len(waiting) > 5 else ""))
    return 2 if waiting else 0


def show_changes(got):
    """Prints them. -> the exit code: 0 nothing hidden, 1 something hidden, 2 a file could not be read."""
    asked = [f for f in got.found if not f.handler.reason]
    given = [f for f in got.found if f.handler.reason]
    for path, h in asked:
        print("%s:%d  %s  (%s)" % (path, h.line, h.head[:100], h.why))
    if asked:
        print("\n%s nobody would see (%s read)\n%s" % (_many(len(asked), "new error handler"), _many(got.read, "file"), HOW_TO_ANSWER))
    elif not got.read and not got.unread:
        print("who-sees-it: nothing to read, this change has no Python, JavaScript or TypeScript file outside the tests")
    elif not given and not got.unread:
        print("who-sees-it: no new error handler hides its failure (%s read)" % _many(got.read, "file"))
    if given:
        print("%s%s with a reason. Whoever reads the change, read these too:" % ("\n" if asked else "", _many(len(given), "new error handler")))
    for path, h in given:                                      # of a long one the end, where the handler's own comment is
        print("%s:%d  %s" % (path, h.line, h.reason if len(h.reason) < 200 else '"... ' + h.reason[-180:].split(" ", 1)[1]))
    for path in got.unread:
        print("could not read %s" % path)
    return 2 if got.unread else 1 if asked else 0


def show_fixes(got, others, proved=False):
    """Prints them. -> the exit code: 0 when every fix has its two tests (and is proved, when that was asked), 1 when one has not, 2 when it cannot tell."""
    for fix in got:
        if fix.wrong or fix.unsure or fix.proof:
            print("\n    ".join(["%s  %s" % (fix.commit[:9], fix.subject[:90])] + (fix.wrong or fix.unsure or fix.proof)))
    bad, unsure, bare = sum(bool(f.wrong) for f in got), sum(bool(f.unsure) for f in got), sum(not f.tests for f in got)
    good = len(got) - bad - unsure
    print("who-sees-it: %s: %s%s%s" % (
        _many(len(got), "fix", "fixes"),
        "%d proved, %d not proved, %d could not be checked" % (good, bad, unsure) if proved else "%s both tests, %d do not" % (_many(good, "names", "name"), bad),
        ". %s no test file" % _many(bare, "changes", "change") if bare else "",
        ". %s not say in its first line that it is a fix" % _many(others, "other commit does", "other commits do") if others else ""))
    return 1 if bad else 2 if unsure else 0


def _options():
    ask = argparse.ArgumentParser(prog="who_sees_it.py", description="Two questions about a change: would the test of a fix have caught the fault, and if something new fails, who finds out?")
    sub = ask.add_subparsers(dest="what", required=True)
    one = sub.add_parser("catches", help="new error handlers that hide the failure")
    two = sub.add_parser("fixes", help="fixes that do not name their two tests, or whose test does not see the fault")
    for p in (one, two):
        p.add_argument("base", help="where the change started, for example main. The change has to be committed")
        p.add_argument("tip", nargs="?", default="HEAD", help="where it ends (default: HEAD, your last commit)")
    one.add_argument("--strict", action="store_true", help="ask about narrow errors too (KeyError), and treat every log line as unseen")
    one.add_argument("--tests", action="store_true", help="read test files too")
    one.add_argument("--comments", action="store_true", help='take any comment of four words or more for a reason, not only "seen:" and "quiet:"')
    two.add_argument("--word", default=FIX, metavar="REGEX", help="how the first line of a fix starts (default: fix, fixes, fixed, bugfix or hotfix, also after a word and a colon)")
    two.add_argument("--allow-none", action="store_true", help="it is fine when no commit is a fix (exit code 0 instead of 2)")
    two.add_argument("--prove", metavar="COMMAND", help='run the tests, with the fix and without: "python3 -m pytest -q {test}" or "npx jest {file} -t {name}"')
    two.add_argument("--link", action="append", default=[], metavar="PATH", help="something the tests need that is not in git, for example .env (node_modules, .venv and venv are linked by themselves)")
    two.add_argument("--seconds", type=int, default=300, help="how long one test may take (default: 300)")
    return ask


def look(given):
    """Does what was asked. -> the exit code"""
    try:
        repo = git(".", "rev-parse", "--show-toplevel").strip()
    except GitError:
        raise GitError("this folder is not in a git project")
    waiting = not_committed(repo, getattr(given, "tests", False)) if given.tip == "HEAD" else []
    n = len(commits(repo, given.base, given.tip))
    if not n:
        print("who-sees-it: nothing to look at, there is no commit between %s and %s" % (given.base, given.tip))
        return show_waiting(waiting) or 2
    if given.what == "catches":
        code = show_changes(changes(repo, given.base, given.tip, given.strict, given.tests, given.comments))
        later = show_waiting(waiting)
        return code or later
    got, others = fixes(repo, given.base, given.tip, given.word, given.prove, given.seconds, given.link)
    if got:
        return show_fixes(got, others, bool(given.prove))
    print("who-sees-it: none of the %s between %s and %s says in its first line that it is a fix (fix, fixes, fixed, bugfix or hotfix at the start; "
          "--word for your own) and changes more than documentation. Merge commits are not read" % (_many(n, "commit"), given.base, given.tip))
    return 0 if given.allow_none else 2


def main(argv=None):
    try:
        return look(_options().parse_args(argv))
    except (GitError, CannotRun) as e:
        print("who-sees-it: %s" % str(e).split("\n")[0], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
