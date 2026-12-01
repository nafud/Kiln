"""Link check over the built site.

`zensical build --strict` fails on a Markdown link to a missing page
and on a #fragment that matches no heading. It says nothing about a
missing image or other asset, about an absolute link, or about a nav
entry whose file does not exist. This closes those gaps by reading the
result instead of the source: every internal href and src in every
built page must resolve to a file in site/ (and, for a #fragment, to
an id in that file), and every nav entry in zensical.toml must name a
file under docs/. CI runs it after the strict build (build-check.yml);
locally:

    zensical build --strict
    python tests/links.py

Standard library only. The exit code is 1 when anything is reported.
"""

import html
import os
import re
import sys
import tomllib
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
DOCS = os.path.join(ROOT, "docs")
CONFIG = os.path.join(ROOT, "zensical.toml")

ATTRIBUTE = re.compile(r"""\s(href|src)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
ANCHOR = re.compile(r"""\s(?:id|name)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")

anchors = {}


def page_anchors(path):
    """The ids (and legacy names) a built page can be linked into."""
    if path not in anchors:
        with open(path, encoding="utf-8") as handle:
            anchors[path] = {a or b for a, b in ANCHOR.findall(handle.read())}
    return anchors[path]


def check_page(path, problems):
    directory = os.path.dirname(path)
    shown = os.path.relpath(path, SITE)
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    for _, double, single in ATTRIBUTE.findall(source):
        url = html.unescape(double or single)
        # Another origin (the monthly link-check workflow owns those),
        # or a data:/mailto:/javascript: URL.
        if SCHEME.match(url) or url.startswith("//"):
            continue
        if url.startswith("/"):
            problems.append(f"{shown}: absolute link {url!r} (write it relative)")
            continue
        target, _, fragment = url.partition("#")
        target = urllib.parse.unquote(target.split("?", 1)[0])
        resolved = os.path.normpath(os.path.join(directory, target)) if target else path
        if os.path.isdir(resolved):
            resolved = os.path.join(resolved, "index.html")
        if not os.path.isfile(resolved):
            problems.append(f"{shown}: {url!r} points at nothing in the built site")
            continue
        fragment = urllib.parse.unquote(fragment)
        if fragment and resolved.endswith(".html") and fragment not in page_anchors(resolved):
            problems.append(f"{shown}: {url!r} names an anchor the target page lacks")


def nav_files(entries):
    """Every file path named in the nav tree, at any depth."""
    for entry in entries:
        value = next(iter(entry.values())) if isinstance(entry, dict) else entry
        if isinstance(value, list):
            yield from nav_files(value)
        elif not SCHEME.match(value):
            yield value


def main():
    if not os.path.isdir(SITE):
        print("site/ not found — run `zensical build --strict` first", file=sys.stderr)
        return 2
    problems = []
    pages = 0
    for directory, _, files in os.walk(SITE):
        for name in files:
            # 404.html is served at any depth, so its URLs are
            # root-relative by design (/Kiln/...) and resolve against
            # the deployed base, not against site/.
            if name.endswith(".html") and not (directory == SITE and name == "404.html"):
                check_page(os.path.join(directory, name), problems)
                pages += 1
    with open(CONFIG, "rb") as handle:
        nav = tomllib.load(handle)["project"]["nav"]
    entries = list(nav_files(nav))
    for entry in entries:
        if not os.path.isfile(os.path.join(DOCS, entry)):
            problems.append(f"zensical.toml: nav entry {entry!r} names no file under docs/")
    for problem in sorted(problems):
        print(f"FAIL {problem}")
    if problems:
        print(f"\n{len(problems)} problem(s)")
        return 1
    print(f"ok   {pages} pages and {len(entries)} nav entries, every internal link resolves")
    return 0


if __name__ == "__main__":
    sys.exit(main())
