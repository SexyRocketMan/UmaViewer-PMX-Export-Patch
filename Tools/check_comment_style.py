"""Comment style: the mechanical half of the rule in `AGENTS.md`.

    python Tools/check_comment_style.py [--path <dir-or-file> ...] [--strict] [--selftest]

A comment explains the code to the next reader. It is not a log of how the code got here: no session narrative, nothing
addressed to a reviewer, no first person. Those phrasings are an error. Block length is a warning by default (`--strict`
makes it an error too), because the tree predates the rule and a lint that is red on day one gets switched off.

Exit 1 when an error was found, 0 otherwise. `--selftest` runs the detector over samples whose verdict is known, so the
gate can be shown to fail.
"""
import argparse
import ast
import io
import os
import re
import sys
import tokenize

#: Phrases that only make sense as a story about the work rather than a fact about the code. Matched case-insensitively.
BANNED = (
    r"\bthe first version\b",
    r"\bthe first attempt\b",
    r"\ban audit(?:or)?\b",
    r"\bthe auditor\b",
    r"\bthe user said\b",
    r"\bthe user asked\b",
    r"\bas agreed\b",
    r"\bper the review\b",
    r"\bthe reviewer\b",
    r"\bmeasured before the fix\b",
    r"\bwas reverted\b",
    r"\bI found\b",
    r"\bwe found\b",
    r"\bI hit\b",
    r"\bwe hit\b",
    r"\bin this session\b",
    r"\bthe conversation\b",
)
#: Comments longer than this many lines in a row are reported; more than `LONG_HARD` is always an error.
LONG_WARN = 6
LONG_HARD = 14


def comment_lines(path):
    """`[(line number, text)]` for every comment and docstring in a Python file."""
    with open(path, "rb") as handle:
        source = handle.read()
    found = []
    try:
        for token in tokenize.tokenize(io.BytesIO(source).readline):
            if token.type == tokenize.COMMENT:
                found.append((token.start[0], token.string))
    except (tokenize.TokenError, IndentationError):
        pass
    try:
        tree = ast.parse(source.decode("utf-8", "replace"))
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            doc = ast.get_docstring(node, clean=False)
            if doc:
                found.append((getattr(node, "lineno", 0), doc))
    return found


def blocks(texts):
    """Consecutive-line comment blocks, as `(lines, text)` pairs, for the length rule."""
    runs, current = [], []
    for line, text in texts:
        if current and line == current[-1][0] + 1:
            current.append((line, text))
        else:
            if current:
                runs.append(current)
            current = [(line, text)]
    if current:
        runs.append(current)
    return [(" ".join(text for _line, text in run), len(run)) for run in runs]


def check(path):
    """`(errors, warnings)` for one file, each a list of `(line, message)`."""
    errors, warnings = [], []
    texts = comment_lines(path)
    for line, text in texts:
        for phrase in BANNED:
            if re.search(phrase, text, re.IGNORECASE):
                errors.append((line, "session narrative or first person: %r"
                               % re.search(phrase, text, re.IGNORECASE).group(0)))
                break
    for text, length in blocks(texts):
        if length > LONG_HARD:
            errors.append((0, "%d-line comment block (hard limit %d)" % (length, LONG_HARD)))
        elif length > LONG_WARN:
            warnings.append((0, "%d-line comment block (soft limit %d)" % (length, LONG_WARN)))
    return errors, warnings


def python_files(paths):
    for path in paths:
        if os.path.isfile(path) and path.endswith(".py"):
            yield path
        elif os.path.isdir(path):
            for root, _dirs, files in os.walk(path):
                if ".git" in root or "__pycache__" in root:
                    continue
                for name in files:
                    if name.endswith(".py"):
                        yield os.path.join(root, name)


def selftest():
    """The detector, on samples whose verdict is known: it must catch each rule and pass clean text."""
    import tempfile
    samples = {
        "clean": "# Polygons get the merged-onlies; the pop shifts the rest.\ndef f():\n    return 1\n",
        "narrative": "# The first version of this wrote the value twice.\ndef f():\n    return 1\n",
        "first person": "# I found that the pop shifts indices itself.\ndef f():\n    return 1\n",
        "reviewer": "# Per the review, the attribute is remapped here.\ndef f():\n    return 1\n",
        "long": "\n".join("# line %d of a very long block" % index for index in range(16))
        + "\ndef f():\n    return 1\n",
    }
    expected = {"clean": (0, 0), "narrative": (1, 0), "first person": (1, 0), "reviewer": (1, 0),
                "long": (1, 0)}
    failed = 0
    for name, source in samples.items():
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as handle:
            handle.write(source)
            path = handle.name
        try:
            errors, warnings = check(path)
        finally:
            os.unlink(path)
        want_errors, want_warnings = expected[name]
        ok = len(errors) >= want_errors and len(warnings) >= want_warnings
        print("CHECK %-40s %s   %d error(s), %d warning(s) (wanted >= %d/%d)"
              % ("the %r sample" % name, "PASS" if ok else "FAIL", len(errors), len(warnings),
                 want_errors, want_warnings))
        failed += 0 if ok else 1
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", action="append", default=[], help="file or directory to scan")
    parser.add_argument("--strict", action="store_true", help="treat long blocks as errors")
    parser.add_argument("--selftest", action="store_true")
    options = parser.parse_args()
    if options.selftest:
        return selftest()
    paths = options.path or [os.path.dirname(os.path.abspath(__file__))]
    total_errors = total_warnings = 0
    for path in sorted(python_files(paths)):
        errors, warnings = check(path)
        if options.strict:
            errors, warnings = errors + warnings, []
        if not errors and not warnings:
            continue
        print("%s: %d error(s), %d warning(s)" % (os.path.basename(path), len(errors), len(warnings)))
        for line, message in (errors + warnings)[:6]:
            print("    %s%s" % ("%d: " % line if line else "", message))
        total_errors += len(errors)
        total_warnings += len(warnings)
    print("TOTAL %d error(s), %d warning(s) over %d file(s)"
          % (total_errors, total_warnings, len(list(python_files(paths)))))
    return 1 if total_errors else 0


if __name__ == "__main__":
    sys.exit(main())
