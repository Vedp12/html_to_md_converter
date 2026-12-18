"""HTML -> Markdown converter.

Usage as a library:
    HtmlToMdConverter().convert_file("page.html", export_folder="md_out")

Usage from the command line:
    python html_to_md.py page.html [-o md_out]
    python html_to_md.py some_folder -r [-o md_out]

`export_folder` is resolved relative to the folder of each HTML file (an
absolute path also works). If it is omitted, the .md file is written next to
the .html file.
"""
from __future__ import annotations

import argparse
import codecs
import os
import re
from html.parser import HTMLParser
from shutil import copyfile
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote

# Elements that never have an end tag (so they must never be pushed on the stack).
VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input",
     "link", "meta", "param", "source", "track", "wbr"}
)

# Elements whose content is dropped completely (void ones are simply ignored).
IGNORED_TAGS = frozenset(
    {"style", "script", "noscript", "template", "svg", "symbol",
     "iframe", "canvas", "meta", "link", "base"}
)

HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6, "title": 1}

BLOCK_TAGS = frozenset(
    {"p", "div", "section", "article", "header", "footer", "nav", "main",
     "aside", "figure", "figcaption", "form", "fieldset", "address",
     "details", "summary", "dl", "dt", "dd", "center", "caption", "body"}
)

INLINE_MARKS = {
    "b": "**", "strong": "**",
    "i": "*", "em": "*",
    "del": "~~", "s": "~~", "strike": "~~",
}

_WS = re.compile(r"[ \t\r\n\f]+")


def _url(value: str) -> str:
    """Make a URL safe to put inside Markdown's (...)."""
    return value.strip().replace(" ", "%20").replace("(", "%28").replace(")", "%29")


class Converter(HTMLParser):
    """Stack based HTML parser that produces Markdown in `md_file`."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        # Output is a stack of buffers: links, list items, table cells, quotes
        # and emphasis are collected in their own buffer and post-processed
        # when their closing tag arrives.
        self._buffers: List[List[str]] = [[]]
        self._stack: List[dict] = []      # currently open (non-void) elements
        self._tables: List[dict] = []
        self._pre_depth = 0               # >0 while inside a code block
        self._skip_tag: Optional[str] = None   # ignored element being skipped
        self._skip_depth = 0
        self.related_data: List[str] = []

    # ------------------------------------------------------------------ output
    @property
    def md_file(self) -> str:
        return "".join("".join(b) for b in self._buffers).strip()

    def _write(self, text: str) -> None:
        if text:
            self._buffers[-1].append(text)

    def _push(self) -> None:
        self._buffers.append([])

    def _pop(self) -> str:
        return "".join(self._buffers.pop())

    def _last_char(self) -> str:
        for buf in reversed(self._buffers):
            for chunk in reversed(buf):
                if chunk:
                    return chunk[-1]
        return ""

    def _trailing_newlines(self, limit: int) -> int:
        """Newlines at the end of the output (limit also at document start)."""
        n = 0
        for buf in reversed(self._buffers):
            for chunk in reversed(buf):
                for ch in reversed(chunk):
                    if ch == "\n":
                        n += 1
                        if n >= limit:
                            return n
                    elif ch not in " \t":
                        return n
        return limit

    def _rstrip_spaces(self) -> None:
        buf = self._buffers[-1]
        while buf:
            stripped = buf[-1].rstrip(" ")
            if stripped:
                buf[-1] = stripped
                return
            buf.pop()

    def _line_break(self) -> None:
        """Make sure the output ends with a newline."""
        if self._pre_depth:
            if self._last_char() not in ("", "\n"):
                self._write("\n")
            return
        self._rstrip_spaces()
        need = 1 - self._trailing_newlines(1)
        if need > 0:
            self._write("\n")

    def _block(self) -> None:
        """Make sure the output ends with a blank line (idempotent, so nested
        divs/paragraphs never pile up empty lines)."""
        if self._pre_depth:
            self._line_break()
            return
        self._rstrip_spaces()
        need = 2 - self._trailing_newlines(2)
        if need > 0:
            self._write("\n" * need)

    # ------------------------------------------------------------- HTMLParser
    def handle_starttag(self, tag, attrs):
        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return
        attrs = {k: (v or "") for k, v in attrs}

        if tag in IGNORED_TAGS:
            if tag not in VOID_TAGS:
                self._skip_tag, self._skip_depth = tag, 1
            return
        if tag in VOID_TAGS:
            self._handle_void(tag, attrs)
            return

        self._auto_close(tag)
        node = {"tag": tag, "kind": "none"}
        self._start(tag, attrs, node)
        self._stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self._skip_tag:
            if tag == self._skip_tag:
                self._skip_depth -= 1
                if self._skip_depth == 0:
                    self._skip_tag = None
            return
        if tag in VOID_TAGS:
            return
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i]["tag"] == tag:
                while len(self._stack) > i:
                    self._end(self._stack.pop())
                return
        # stray end tag: ignore

    def handle_data(self, data):
        if self._skip_tag:
            return
        if self._pre_depth:
            self._write(data)
            return
        text = _WS.sub(" ", data.replace("\xa0", " "))
        if text.startswith(" "):
            last = self._last_char()
            if last == "" or last.isspace():
                text = text.lstrip(" ")
        self._write(text)

    def close(self):
        super().close()
        self._skip_tag = None
        while self._stack:
            self._end(self._stack.pop())

    # ---------------------------------------------------------- element logic
    def _handle_void(self, tag, attrs):
        if tag == "br":
            if self._pre_depth:
                self._write("\n")
            else:
                self._rstrip_spaces()
                self._write("  \n")
        elif tag == "hr":
            self._block()
            self._write("***")
            self._block()
        elif tag == "img":
            src = attrs.get("src", "").strip()
            if not src:
                return
            alt = attrs.get("alt") or attrs.get("data-filename") or "image"
            alt = alt.replace("\n", " ")
            if "://" not in src and not src.startswith("data:"):
                self.related_data.append(src)
            self._write(f"![{alt}]({_url(src)})")

    def _auto_close(self, tag):
        """Handle optional end tags (<li>, <td>, <th>, <tr>)."""
        if tag == "li":
            self._close_innermost({"li"}, {"ul", "ol"})
        elif tag in ("td", "th"):
            self._close_innermost({"td", "th"}, {"tr", "table"})
        elif tag == "tr":
            self._close_innermost({"tr"}, {"table"})

    def _close_innermost(self, targets, stop):
        for i in range(len(self._stack) - 1, -1, -1):
            t = self._stack[i]["tag"]
            if t in stop:
                return
            if t in targets:
                while len(self._stack) > i:
                    self._end(self._stack.pop())
                return

    def _set_fence_lang(self, attrs):
        parent = self._stack[-1] if self._stack else None
        if not parent or parent["kind"] != "pre" or not parent.get("slot") or parent.get("lang"):
            return
        for cls in attrs.get("class", "").split():
            if cls.startswith(("language-", "lang-")):
                lang = cls.split("-", 1)[1]
                buf, idx = parent["slot"]
                buf[idx] = "```" + lang
                parent["lang"] = lang
                return

    def _start(self, tag, attrs, node):
        style = attrs.get("style", "").lower()
        is_pre = tag in ("pre", "en-codeblock") or (tag == "div" and "codeblock" in style)

        # Inside a code block almost everything is plain text.
        if self._pre_depth and not is_pre:
            if tag in BLOCK_TAGS:
                node["kind"] = "preblock"
                self._line_break()
            elif tag == "code":
                self._set_fence_lang(attrs)
            return

        if is_pre:
            node["kind"] = "pre"
            self._block()
            node["fence"] = self._pre_depth == 0
            if node["fence"]:
                self._write("```")
                buf = self._buffers[-1]
                node["slot"] = (buf, len(buf) - 1)
                self._write("\n")
            self._pre_depth += 1

        elif tag in HEADINGS:
            node["kind"] = "block"
            self._block()
            self._write("#" * HEADINGS[tag] + " ")

        elif tag in ("ul", "ol"):
            nested = any(n["tag"] == "li" for n in self._stack)
            (self._line_break if nested else self._block)()
            try:
                start = int(attrs.get("start", "1"))
            except ValueError:
                start = 1
            node.update(kind="list", ordered=tag == "ol", n=start - 1, nested=nested)

        elif tag == "li":
            lst = next((n for n in reversed(self._stack) if n["kind"] == "list"), None)
            if lst and lst["ordered"]:
                lst["n"] += 1
                marker = f"{lst['n']}. "
            else:
                marker = "* "
            self._line_break()
            node.update(kind="li", marker=marker)
            self._push()

        elif tag == "blockquote":
            self._block()
            node["kind"] = "quote"
            self._push()

        elif tag in INLINE_MARKS:
            mark = INLINE_MARKS[tag]
            if not any(n.get("mark") == mark for n in self._stack):
                node.update(kind="inline", mark=mark)
                self._push()

        elif tag in ("code", "kbd", "samp", "tt"):
            node["kind"] = "code"
            self._push()

        elif tag == "a":
            href = attrs.get("href", "").strip()
            node.update(kind="link", href=href)
            low = href.lower()
            if (href and "://" not in href and "@" not in href
                    and not low.endswith("html")
                    and not low.startswith(("#", "mailto:", "tel:", "javascript:", "data:"))):
                self.related_data.append(href)
            self._push()

        elif tag == "table":
            node["kind"] = "table"
            self._block()
            table = {"rows": [], "row": None}
            node["table"] = table
            self._tables.append(table)

        elif tag == "tr" and self._tables:
            node.update(kind="row", table=self._tables[-1])
            node["table"]["row"] = []

        elif tag in ("td", "th") and self._tables and self._tables[-1]["row"] is not None:
            try:
                span = max(1, int(attrs.get("colspan", "1")))
            except ValueError:
                span = 1
            node.update(kind="cell", table=self._tables[-1], span=span)
            self._push()

        elif tag in BLOCK_TAGS or tag in ("tr", "td", "th"):
            node["kind"] = "block"
            self._block()

    def _end(self, node):
        kind = node["kind"]

        if kind == "block":
            self._block()

        elif kind == "preblock":
            self._line_break()

        elif kind == "pre":
            self._pre_depth -= 1
            if node["fence"]:
                if self._last_char() not in ("", "\n"):
                    self._write("\n")
                self._write("```")
                self._block()
            else:
                self._line_break()

        elif kind == "list":
            (self._line_break if node["nested"] else self._block)()

        elif kind == "li":
            text = self._pop().strip()
            marker = node["marker"]
            indent = " " * len(marker)
            lines = text.split("\n")
            out = marker + lines[0]
            for line in lines[1:]:
                out += "\n" + (indent + line if line.strip() else "")
            self._write(out + "\n")

        elif kind == "quote":
            text = self._pop().strip("\n")
            if text.strip():
                self._write("\n".join(("> " + l).rstrip() for l in text.split("\n")))
            self._block()

        elif kind == "inline":
            text = self._pop()
            core = text.strip()
            if not core:
                self._write(text)
                return
            lead = " " if text[:1].isspace() else ""
            trail = " " if text[-1:].isspace() else ""
            mark = node["mark"]
            self._write(f"{lead}{mark}{core}{mark}{trail}")

        elif kind == "code":
            text = _WS.sub(" ", self._pop()).strip()
            if text:
                fence = "``" if "`" in text else "`"
                pad = " " if "`" in text else ""
                self._write(f"{fence}{pad}{text}{pad}{fence}")

        elif kind == "link":
            text = self._pop()
            core = _WS.sub(" ", text).strip()
            href = node["href"]
            if href and core:
                lead = " " if text[:1].isspace() else ""
                trail = " " if text[-1:].isspace() else ""
                self._write(f"{lead}[{core}]({_url(href)}){trail}")
            else:
                self._write(text)

        elif kind == "cell":
            text = _WS.sub(" ", self._pop()).strip().replace("|", "\\|")
            row = node["table"]["row"]
            if row is not None:
                row.append(text)
                row.extend([""] * (node["span"] - 1))

        elif kind == "row":
            table = node["table"]
            if table["row"]:
                table["rows"].append(table["row"])
            table["row"] = None

        elif kind == "table":
            table = node["table"]
            self._tables = [t for t in self._tables if t is not table]
            rows = table["rows"]
            if rows:
                width = max(len(r) for r in rows)
                lines = []
                for i, r in enumerate(rows):
                    r = r + [""] * (width - len(r))
                    lines.append("| " + " | ".join(r) + " |")
                    if i == 0:
                        lines.append("|" + " --- |" * width)
                self._write("\n".join(lines))
            self._block()

    # ------------------------------------------------------------------ misc
    def save_file(self, filename: str = "export.md") -> None:
        with codecs.open(filename, "w", "utf-8") as file:
            file.write(self.md_file + "\n")


class HtmlToMdConverter:
    @staticmethod
    def _convert_to_markdown(html: str) -> Tuple[str, List[str]]:
        converter = Converter()
        converter.feed(html)
        converter.close()
        return converter.md_file, converter.related_data

    @staticmethod
    def _open_file(file: str) -> str:
        with codecs.open(file, "r", "utf-8") as fh:
            return fh.read()

    @staticmethod
    def _save_file(
        markdown_text: str,
        complete_path_to_filename: str,
        export_folder: Optional[str] = None,
        related_data: Optional[List[str]] = None,
    ) -> str:
        base_path, filename = os.path.split(complete_path_to_filename)
        export_dir = os.path.join(base_path, export_folder) if export_folder else base_path
        os.makedirs(export_dir or ".", exist_ok=True)
        path_to_new_file = os.path.join(export_dir, os.path.splitext(filename)[0] + ".md")

        # Copy images / attachments that the markdown refers to.
        for ref in related_data or []:
            rel = os.path.normpath(unquote(ref).split("?")[0].split("#")[0])
            if not rel or rel == "." or os.path.isabs(rel) or rel.startswith(".."):
                continue
            src = os.path.join(base_path, rel)
            dst = os.path.join(export_dir, rel)
            if not os.path.isfile(src) or os.path.abspath(src) == os.path.abspath(dst):
                continue
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
            copyfile(src, dst)

        with codecs.open(path_to_new_file, "w", "utf-8") as file:
            file.write(markdown_text.strip() + "\n")
        return path_to_new_file

    def convert_file(self, filename: str, export_folder: Optional[str] = None) -> str:
        html = self._open_file(filename)
        md_text, related_data = self._convert_to_markdown(html)
        return self._save_file(md_text, filename, export_folder, related_data)

    def convert_all_files_in_folder(
        self, folder: str, export_folder: Optional[str] = None
    ) -> None:
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path) and name.lower().endswith((".html", ".htm")):
                self.convert_file(path, export_folder)

    def convert_all_files_in_directory_tree(
        self, folder: str, export_folder: Optional[str] = None
    ) -> None:
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path) and name.lower().endswith((".html", ".htm")):
                self.convert_file(path, export_folder)
            elif os.path.isdir(path):
                if export_folder and not os.path.isabs(export_folder) and name == export_folder:
                    continue  # don't walk into our own output folder
                self.convert_all_files_in_directory_tree(path, export_folder)


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert HTML files to Markdown.")
    parser.add_argument("path", help="HTML file or folder")
    parser.add_argument("-o", "--output", help="export folder (relative to each HTML file)")
    parser.add_argument("-r", "--recursive", action="store_true", help="walk sub-folders")
    args = parser.parse_args()

    conv = HtmlToMdConverter()
    if os.path.isdir(args.path):
        if args.recursive:
            conv.convert_all_files_in_directory_tree(args.path, args.output)
        else:
            conv.convert_all_files_in_folder(args.path, args.output)
    else:
        print(conv.convert_file(args.path, args.output))


if __name__ == "__main__":
    main()
