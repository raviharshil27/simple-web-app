#!/usr/bin/env python3
"""Static HTML checks using only the standard library.

Usage: verify_html.py FILE_OR_DIR [...]
Exit code 1 if any error-level issue is found.
"""
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse, unquote

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "source", "track", "wbr"}
# Tags whose end tag may be omitted; don't flag them as unclosed.
OPTIONAL_END = {"p", "li", "dt", "dd", "tr", "td", "th", "thead", "tbody",
                "tfoot", "option", "optgroup", "colgroup", "html", "head", "body"}
REF_ATTRS = {("script", "src"), ("link", "href"), ("img", "src"), ("a", "href"),
             ("source", "src"), ("video", "src"), ("audio", "src"), ("iframe", "src")}


class Checker(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.issues = []  # (level, line, message)
        self.stack = []
        self.ids = {}
        self.label_for = set()
        self.inputs = []  # (line, attrs, inside_label)
        self.headings = []
        self.seen = set()
        self.doctype = False
        self.html_attrs = None
        self.in_title = False
        self.title_text = ""
        self.text_buf = None  # collects text for a, button
        self.text_tag = None
        self.text_line = 0
        self.text_attrs = {}
        self.label_depth = 0

    def add(self, level, msg, line=None):
        self.issues.append((level, line or self.getpos()[0], msg))

    def handle_decl(self, decl):
        if decl.lower().startswith("doctype"):
            self.doctype = True

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        line = self.getpos()[0]
        self.seen.add(tag)
        if tag == "html":
            self.html_attrs = a
        if "id" in a:
            if a["id"] in self.ids:
                self.add("error", f"duplicate id '{a['id']}' (first at line {self.ids[a['id']]})")
            else:
                self.ids[a["id"]] = line
        if tag == "title":
            self.in_title = True
        if tag == "meta" and "charset" in a:
            self.seen.add("meta-charset")
        if tag == "meta" and a.get("name") == "viewport":
            self.seen.add("meta-viewport")
        if tag == "img" and "alt" not in a:
            self.add("error", "<img> missing alt attribute")
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append((int(tag[1]), line))
        if tag == "label":
            self.label_depth += 1
            if "for" in a:
                self.label_for.add(a["for"])
        if tag in ("input", "select", "textarea") and a.get("type") not in ("hidden", "submit", "button", "reset"):
            self.inputs.append((line, a, self.label_depth > 0))
        if tag in ("a", "button"):
            self.text_buf, self.text_tag, self.text_line, self.text_attrs = [], tag, line, a
        if tag == "a" and "href" not in a and "name" not in a and "id" not in a:
            self.add("warn", "<a> without href")
        for name in ("src", "href"):
            if (tag, name) in REF_ATTRS and a.get(name):
                self.check_ref(tag, name, a[name], line)
        if tag not in VOID:
            self.stack.append((tag, line))

    def handle_startendtag(self, tag, attrs):
        # Self-closing syntax: process attrs but don't push onto the stack.
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        line = self.getpos()[0]
        if tag == "title":
            self.in_title = False
        if tag == "label":
            self.label_depth = max(0, self.label_depth - 1)
        if tag == self.text_tag and self.text_buf is not None:
            text = "".join(self.text_buf).strip()
            has_name = text or any(k in self.text_attrs for k in ("aria-label", "aria-labelledby", "title"))
            if not has_name:
                self.add("warn", f"<{tag}> has no accessible name (empty text, no aria-label)", self.text_line)
            self.text_buf = self.text_tag = None
        if tag in VOID:
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for t, l in self.stack[i + 1:]:
                    if t not in OPTIONAL_END:
                        self.add("error", f"<{t}> opened at line {l} is never closed", l)
                del self.stack[i:]
                return
        self.add("error", f"stray </{tag}> with no matching open tag", line)

    def handle_data(self, data):
        if self.in_title:
            self.title_text += data
        if self.text_buf is not None:
            self.text_buf.append(data)

    def check_ref(self, tag, name, value, line):
        u = urlparse(value)
        if u.scheme or value.startswith(("//", "#", "data:", "mailto:", "javascript:")):
            return
        target = (self.path.parent / unquote(u.path)).resolve() if u.path else None
        if target is not None and not target.exists():
            self.add("error", f"{tag} {name}='{value}' points to a missing file", line)

    def finish(self):
        self.close()
        for t, l in self.stack:
            if t not in OPTIONAL_END:
                self.add("error", f"<{t}> opened at line {l} is never closed", l)
        if not self.doctype:
            self.add("error", "missing <!DOCTYPE html> (browser falls into quirks mode)", 1)
        if not (self.html_attrs or {}).get("lang"):
            self.add("error", "<html> missing lang attribute", 1)
        if not self.title_text.strip():
            self.add("error", "missing or empty <title>", 1)
        if "meta-charset" not in self.seen:
            self.add("warn", "missing <meta charset>", 1)
        if "meta-viewport" not in self.seen:
            self.add("warn", "missing <meta name=viewport> (poor mobile rendering)", 1)
        h1 = [h for h in self.headings if h[0] == 1]
        if not h1:
            self.add("warn", "no <h1> on the page", 1)
        elif len(h1) > 1:
            self.add("warn", f"{len(h1)} <h1> elements; expected one", h1[1][1])
        prev = 0
        for lvl, line in self.headings:
            if prev and lvl > prev + 1:
                self.add("warn", f"heading level jumps h{prev} -> h{lvl}", line)
            prev = lvl
        for line, a, in_label in self.inputs:
            if not (in_label or a.get("id") in self.label_for or "aria-label" in a
                    or "aria-labelledby" in a or "title" in a):
                self.add("error", f"<{'input'}> form control has no label", line)
        return sorted(self.issues, key=lambda x: x[1])


def check(path):
    c = Checker(path)
    c.feed(path.read_text(encoding="utf-8", errors="replace"))
    return c.finish()


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    files = []
    for arg in argv:
        p = Path(arg)
        files += sorted(p.rglob("*.html")) if p.is_dir() else [p]
    errors = 0
    for f in files:
        issues = check(f)
        print(f"\n{f}: {sum(i[0]=='error' for i in issues)} errors, {sum(i[0]=='warn' for i in issues)} warnings")
        for level, line, msg in issues:
            print(f"  {level.upper():5} line {line}: {msg}")
        errors += sum(i[0] == "error" for i in issues)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
