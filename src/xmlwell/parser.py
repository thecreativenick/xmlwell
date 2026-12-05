"""A well-formedness checking XML 1.0 parser with namespaces, written from the W3C specs.

parse() returns a list of events, the same ones expat reports with namespace processing on:

    ("start", name, [attr, value, attr, value, ...])
    ("end", name)
    ("text", data)          neighboring character data is merged into one event
    ("pi", target, data)
    ("comment", data)

A namespaced name is reported as "uri}local", and an unprefixed one as just "local". xmlns
attributes are used for namespace processing and not reported.
"""

from __future__ import annotations

import re

XML_NS = "http://www.w3.org/XML/1998/namespace"
XMLNS_NS = "http://www.w3.org/2000/xmlns/"
WS = " \t\n"
PREDEFINED = {"lt": "<", "gt": ">", "amp": "&", "apos": "'", "quot": '"'}

_START = ("A-Z_a-zÀ-ÖØ-öø-˿Ͱ-ͽͿ-῿"
          "‌-‍⁰-↏Ⰰ-⿯、-퟿豈-﷏ﷰ-�"
          "\U00010000-\U000effff")
_REST = _START + r"\-.0-9·̀-ͯ‿-⁀"
# With namespaces on, a name is one or two NCNames joined by a colon.
NCNAME = re.compile(f"[{_START}][{_REST}]*")
QNAME = re.compile(f"[{_START}][{_REST}]*(?::[{_START}][{_REST}]*)?")
ILLEGAL_CHAR = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")
VERSION = re.compile(r"1\.[0-9]+")
ENCNAME = re.compile(r"[A-Za-z][A-Za-z0-9._\-]*")
PUBID = re.compile(r"[ \n\ra-zA-Z0-9\-'()+,./:=?;!*#@$_%]*")


class XMLSyntaxError(ValueError):
    def __init__(self, msg: str, line: int, column: int):
        self.msg, self.line, self.column = msg, line, column
        super().__init__(f"{msg} (line {line}, column {column})")


class Source:
    """Text being read: the document, or the replacement text of an entity."""

    def __init__(self, text: str, entity: str | None = None):
        self.s = text
        self.pos = 0
        self.entity = entity

    def at(self, prefix: str) -> bool:
        return self.s.startswith(prefix, self.pos)

    def eof(self) -> bool:
        return self.pos >= len(self.s)

    def peek(self) -> str:
        return self.s[self.pos:self.pos + 1]


class Parser:
    def __init__(self, text: str):
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        self.doc = Source(text)
        self.events: list[tuple] = []
        self.entities: dict[str, tuple] = {}  # name -> ("internal", text) or ("external", ndata)
        self.param_entities: dict[str, tuple] = {}
        self.external_subset = False
        self.standalone = False
        self.expanding: list[str] = []
        self.stack: list[str] = []  # open element qnames
        self.ns: list[dict[str, str]] = [{"xml": XML_NS}]

    # errors and events

    def fail(self, msg: str, src: Source | None = None):
        src = src or self.doc
        if src is not self.doc:
            pos = self.doc.pos  # report entity errors at the reference in the document
        else:
            pos = src.pos
        s = self.doc.s
        line = s.count("\n", 0, pos) + 1
        col = pos - (s.rfind("\n", 0, pos) + 1)
        raise XMLSyntaxError(msg, line, col)

    def emit_text(self, data: str) -> None:
        if not data:
            return
        if self.events and self.events[-1][0] == "text":
            self.events[-1] = ("text", self.events[-1][1] + data)
        else:
            self.events.append(("text", data))

    # small pieces

    def skip_ws(self, src: Source) -> bool:
        start = src.pos
        s = src.s
        while src.pos < len(s) and s[src.pos] in WS:
            src.pos += 1
        return src.pos > start

    def need_ws(self, src: Source) -> None:
        if not self.skip_ws(src):
            self.fail("whitespace expected", src)

    def expect(self, src: Source, text: str) -> None:
        if not src.at(text):
            self.fail(f"expected {text!r}", src)
        src.pos += len(text)

    def name(self, src: Source, regex=QNAME) -> str:
        m = regex.match(src.s, src.pos)
        if not m:
            self.fail("name expected", src)
        end = m.end()
        if end < len(src.s) and src.s[end] == ":":
            self.fail("a name may have at most one colon", src)
        src.pos = end
        return m[0]

    def quoted(self, src: Source) -> str:
        q = src.peek()
        if q not in ("'", '"'):
            self.fail("quoted value expected", src)
        end = src.s.find(q, src.pos + 1)
        if end < 0:
            self.fail("unterminated literal", src)
        value = src.s[src.pos + 1:end]
        src.pos = end + 1
        return value

    def eq(self, src: Source) -> None:
        self.skip_ws(src)
        self.expect(src, "=")
        self.skip_ws(src)

    def char_ref(self, src: Source) -> str:
        m = re.compile(r"&#(?:x([0-9a-fA-F]+)|([0-9]+));").match(src.s, src.pos)
        if not m:
            self.fail("malformed character reference", src)
        cp = int(m[1], 16) if m[1] else int(m[2])
        if cp > 0x10FFFF or ILLEGAL_CHAR.match(chr(cp)):
            self.fail("reference to an invalid character", src)
        src.pos = m.end()
        return chr(cp)

    def entity_ref(self, src: Source) -> str:
        src.pos += 1
        name = self.name(src, NCNAME)
        self.expect(src, ";")
        return name

    # document

    def parse(self) -> list[tuple]:
        src = self.doc
        bad = ILLEGAL_CHAR.search(src.s)
        if bad:
            src.pos = bad.start()
            self.fail("character not allowed in XML")
        if src.at("<?xml") and src.s[5:6] in (" ", "\t", "\n"):
            self.xml_decl()
        seen_doctype = False
        while True:
            self.skip_ws(src)
            if src.eof():
                self.fail("no root element")
            if src.at("<!--"):
                self.comment(src)
            elif src.at("<?"):
                self.pi(src)
            elif src.at("<!DOCTYPE"):
                if seen_doctype:
                    self.fail("second DOCTYPE")
                seen_doctype = True
                self.doctype()
            elif src.at("<") and not src.at("<!"):
                break
            else:
                self.fail("syntax error")
        self.content(src)
        while True:
            self.skip_ws(src)
            if src.eof():
                return self.events
            if src.at("<!--"):
                self.comment(src)
            elif src.at("<?"):
                self.pi(src)
            else:
                self.fail("junk after the root element")

    def xml_decl(self) -> None:
        src = self.doc
        src.pos = 5
        self.need_ws(src)
        self.expect(src, "version")
        self.eq(src)
        if not VERSION.fullmatch(self.quoted(src)):
            self.fail("bad version number")
        had_ws = self.skip_ws(src)
        if had_ws and src.at("encoding"):
            src.pos += 8
            self.eq(src)
            if not ENCNAME.fullmatch(self.quoted(src)):
                self.fail("bad encoding name")
            had_ws = self.skip_ws(src)
        if had_ws and src.at("standalone"):
            src.pos += 10
            self.eq(src)
            value = self.quoted(src)
            if value not in ("yes", "no"):
                self.fail("standalone must be yes or no")
            self.standalone = value == "yes"
            self.skip_ws(src)
        self.expect(src, "?>")

    def comment(self, src: Source) -> None:
        start = src.pos + 4
        end = src.s.find("--", start)
        if end < 0 or src.s[end + 2:end + 3] != ">":
            self.fail("'--' is not allowed inside a comment", src)
        self.events.append(("comment", src.s[start:end]))
        src.pos = end + 3

    def pi(self, src: Source) -> None:
        src.pos += 2
        target = self.name(src, NCNAME)
        if target.lower() == "xml":
            self.fail("the PI target 'xml' is reserved", src)
        if src.at("?>"):
            data = ""
        else:
            self.need_ws(src)
            end = src.s.find("?>", src.pos)
            if end < 0:
                self.fail("unterminated processing instruction", src)
            data = src.s[src.pos:end]
            src.pos = end
        src.pos += 2
        self.events.append(("pi", target, data))

    def doctype(self) -> None:
        src = self.doc
        src.pos += 9
        self.need_ws(src)
        self.name(src)
        had_ws = self.skip_ws(src)
        if had_ws and (src.at("SYSTEM") or src.at("PUBLIC")):
            self.external_id(src)
            self.external_subset = True
            self.skip_ws(src)
        if src.at("["):
            src.pos += 1
            self.internal_subset()
            self.skip_ws(src)
        self.expect(src, ">")

    def external_id(self, src: Source) -> None:
        if src.at("PUBLIC"):
            src.pos += 6
            self.need_ws(src)
            if not PUBID.fullmatch(self.quoted(src)):
                self.fail("bad public identifier", src)
        else:
            src.pos += 6
        self.need_ws(src)
        self.quoted(src)

    def internal_subset(self) -> None:
        src = self.doc
        while True:
            self.skip_ws(src)
            if src.at("]"):
                src.pos += 1
                return
            if src.at("<!ENTITY"):
                self.entity_decl()
            elif src.at("<!--"):
                self.comment(src)
            elif src.at("<?"):
                self.pi(src)
            elif src.at("%") or src.at("<!ELEMENT") or src.at("<!ATTLIST") or \
                    src.at("<!NOTATION"):
                raise NotImplementedError("parameter entity references and element, "
                                          "attribute list and notation declarations")
            else:
                self.fail("syntax error in the internal subset")

    def entity_decl(self) -> None:
        src = self.doc
        src.pos += 8
        self.need_ws(src)
        table = self.entities
        if src.at("%"):
            src.pos += 1
            self.need_ws(src)
            table = self.param_entities
        name = self.name(src, NCNAME)
        self.need_ws(src)
        if src.at("SYSTEM") or src.at("PUBLIC"):
            self.external_id(src)
            ndata = None
            had_ws = self.skip_ws(src)
            if had_ws and src.at("NDATA") and table is self.entities:
                src.pos += 5
                self.need_ws(src)
                ndata = self.name(src, NCNAME)
            value = ("external", ndata)
        else:
            value = ("internal", self.entity_value(src))
        self.skip_ws(src)
        self.expect(src, ">")
        table.setdefault(name, value)  # the first declaration wins

    def entity_value(self, src: Source) -> str:
        q = src.peek()
        if q not in ("'", '"'):
            self.fail("quoted value expected", src)
        src.pos += 1
        out = []
        s = src.s
        while True:
            if src.eof():
                self.fail("unterminated entity value", src)
            c = s[src.pos]
            if c == q:
                src.pos += 1
                return "".join(out)
            if c == "%":
                self.fail("parameter entity reference in the internal subset", src)
            if c == "&":
                if src.at("&#"):
                    out.append(self.char_ref(src))
                else:
                    start = src.pos
                    self.entity_ref(src)
                    out.append(s[start:src.pos])  # kept as is, expanded where it's used
                continue
            out.append(c)
            src.pos += 1

    # elements

    def content(self, src: Source) -> None:
        """Reads content until the root element closes, or to the end of an entity's text."""
        base = len(self.stack)
        s = src.s
        in_entity = src is not self.doc
        while True:
            if src.eof():
                if in_entity:
                    if len(self.stack) != base:
                        self.fail("element not closed inside its entity", src)
                    return
                self.fail("unclosed element", src)
            c = s[src.pos]
            if c == "<":
                if src.at("</"):
                    src.pos += 2
                    name = self.name(src)
                    self.skip_ws(src)
                    self.expect(src, ">")
                    if len(self.stack) == base and in_entity:
                        self.fail("end tag closes an element opened outside its entity", src)
                    if not self.stack or name != self.stack[-1]:
                        self.fail("mismatched tag", src)
                    self.end_element()
                    if not self.stack:
                        return
                elif src.at("<!--"):
                    self.comment(src)
                elif src.at("<![CDATA["):
                    end = s.find("]]>", src.pos + 9)
                    if end < 0:
                        self.fail("unterminated CDATA section", src)
                    self.emit_text(s[src.pos + 9:end])
                    src.pos = end + 3
                elif src.at("<?"):
                    self.pi(src)
                elif src.at("<!"):
                    self.fail("syntax error", src)
                else:
                    if self.start_element(src) and not self.stack:
                        return
            elif c == "&":
                if src.at("&#"):
                    self.emit_text(self.char_ref(src))
                else:
                    self.content_entity(src)
            else:
                end = len(s)
                for stop in ("<", "&"):
                    i = s.find(stop, src.pos)
                    if 0 <= i < end:
                        end = i
                text = s[src.pos:end]
                if "]]>" in text:
                    src.pos += text.index("]]>")
                    self.fail("']]>' is not allowed in character data", src)
                self.emit_text(text)
                src.pos = end

    def content_entity(self, src: Source) -> None:
        name = self.entity_ref(src)
        if name in PREDEFINED and name not in self.entities:
            self.emit_text(PREDEFINED[name])
            return
        decl = self.entities.get(name)
        if decl is None:
            if self.external_subset and not self.standalone:
                return  # it may be declared in the external subset, which isn't read
            self.fail(f"undefined entity {name!r}", src)
        kind, value = decl
        if kind == "external":
            if value is not None:
                self.fail("reference to an unparsed entity", src)
            return  # external parsed entities aren't fetched, as in expat without a handler
        if name in self.expanding:
            self.fail("recursive entity reference", src)
        self.expanding.append(name)
        self.content(Source(value, name))
        self.expanding.pop()

    def start_element(self, src: Source) -> bool:
        """Reads a start tag; returns True if it was an empty element tag."""
        src.pos += 1
        qname = self.name(src)
        attrs: list[tuple[str, str]] = []
        seen = set()
        while True:
            had_ws = self.skip_ws(src)
            if src.at("/>") or src.at(">"):
                break
            if not had_ws:
                self.fail("whitespace expected before an attribute", src)
            aname = self.name(src)
            self.eq(src)
            value = self.attr_value(src)
            if aname in seen:
                self.fail("duplicate attribute", src)
            seen.add(aname)
            attrs.append((aname, value))
        empty = src.at("/>")
        src.pos += 2 if empty else 1
        self.start_ns(qname, attrs, src)
        self.stack.append(qname)
        if empty:
            self.end_element()
        return empty

    def end_element(self) -> None:
        qname = self.stack.pop()
        self.events.append(("end", self.expand(qname, True, self.doc)))
        self.ns.pop()

    def attr_value(self, src: Source) -> str:
        q = src.peek()
        if q not in ("'", '"'):
            self.fail("quoted attribute value expected", src)
        src.pos += 1
        out: list[str] = []
        self.attr_text(src, q, out)
        return "".join(out)

    def attr_text(self, src: Source, quote: str | None, out: list[str]) -> None:
        s = src.s
        while True:
            if src.eof():
                if quote is None:
                    return
                self.fail("unterminated attribute value", src)
            c = s[src.pos]
            if c == quote:
                src.pos += 1
                return
            if c == "<":
                self.fail("'<' is not allowed in attribute values", src)
            if c == "&":
                if src.at("&#"):
                    out.append(self.char_ref(src))
                    continue
                name = self.entity_ref(src)
                if name in PREDEFINED and name not in self.entities:
                    out.append(PREDEFINED[name])
                    continue
                decl = self.entities.get(name)
                if decl is None:
                    if self.external_subset and not self.standalone:
                        continue
                    self.fail(f"undefined entity {name!r}", src)
                if decl[0] == "external":
                    self.fail("reference to an external entity in an attribute value", src)
                if name in self.expanding:
                    self.fail("recursive entity reference", src)
                self.expanding.append(name)
                self.attr_text(Source(decl[1], name), None, out)
                self.expanding.pop()
                continue
            out.append(" " if c in WS else c)
            src.pos += 1

    # namespaces

    def start_ns(self, qname: str, attrs: list[tuple[str, str]], src: Source) -> None:
        scope = dict(self.ns[-1])
        for aname, value in attrs:
            if aname == "xmlns":
                if value in (XML_NS, XMLNS_NS):
                    self.fail("reserved namespace name", src)
                scope[""] = value
            elif aname.startswith("xmlns:"):
                prefix = aname[6:]
                if prefix == "xmlns":
                    self.fail("the xmlns prefix must not be declared", src)
                if prefix == "xml":
                    if value != XML_NS:
                        self.fail("the xml prefix must not be bound to another namespace", src)
                elif value in (XML_NS, XMLNS_NS):
                    self.fail("prefix bound to a reserved namespace name", src)
                if value == "":
                    self.fail("must not undeclare a prefix", src)
                scope[prefix] = value
        self.ns.append(scope)
        out: list[str] = []
        seen = set()
        for aname, value in attrs:
            if aname == "xmlns" or aname.startswith("xmlns:"):
                continue
            full = self.expand(aname, False, src)
            if full in seen:
                self.fail("duplicate attribute", src)
            seen.add(full)
            out += (full, value)
        self.events.append(("start", self.expand(qname, True, src), out))

    def expand(self, qname: str, is_element: bool, src: Source) -> str:
        scope = self.ns[-1]
        if ":" in qname:
            prefix, local = qname.split(":")
            if prefix == "xmlns":
                self.fail("the xmlns prefix can't be used on elements", src)
            if prefix not in scope:
                self.fail("unbound prefix", src)
            return f"{scope[prefix]}}}{local}"
        uri = scope.get("") if is_element else None
        return f"{uri}}}{qname}" if uri else qname


def parse(text: str | bytes) -> list[tuple]:
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8")
    return Parser(text).parse()
