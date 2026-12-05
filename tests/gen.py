"""Random XML documents, and expat as the reference parser."""

import random

import pyexpat

NAMES = ["a", "b", "item", "x-y", "_z", "n.1", "é"]
PREFIXES = ["p", "q", "xml"]


def expat_events(text):
    p = pyexpat.ParserCreate(namespace_separator="}")
    p.ordered_attributes = True
    ev = []

    def text_event(d):
        if ev and ev[-1][0] == "text":
            ev[-1] = ("text", ev[-1][1] + d)
        else:
            ev.append(("text", d))

    p.StartElementHandler = lambda n, a: ev.append(("start", n, a))
    p.EndElementHandler = lambda n: ev.append(("end", n))
    p.CharacterDataHandler = text_event
    p.ProcessingInstructionHandler = lambda t, d: ev.append(("pi", t, d))
    p.CommentHandler = lambda d: ev.append(("comment", d))
    p.Parse(text, True)
    return ev


class Gen:
    def __init__(self, rng):
        self.rng = rng
        self.entities = []

    def name(self, prefixed=True):
        r = self.rng
        n = r.choice(NAMES)
        if prefixed and r.random() < 0.3:
            n = r.choice(PREFIXES[:2] if r.random() < 0.9 else PREFIXES) + ":" + n
        return n

    def text(self):
        r = self.rng
        parts = []
        for _ in range(r.randint(0, 4)):
            parts.append(r.choice(["hello", " ", "\n", "\r\n", "\t", "&amp;", "&lt;", "&#65;",
                                   "&#x263A;", "]]", ">", "'\"", "ü"]
                                  + [f"&{e};" for e in self.entities]))
        return "".join(parts)

    def attr_value(self):
        r = self.rng
        q = r.choice("'\"")
        v = self.text().replace(q, "").replace("<", "")
        return q + v + q

    def element(self, depth):
        r = self.rng
        name = self.name()
        attrs = []
        if r.random() < 0.3:
            attrs.append(f'xmlns:p="urn:{r.choice("uv")}"')
        if r.random() < 0.2:
            attrs.append('xmlns:q="urn:w"')
        if r.random() < 0.2:
            attrs.append(r.choice(['xmlns="urn:d"', 'xmlns=""']))
        used = set()
        for _ in range(r.randint(0, 3)):
            an = self.name()
            if an in used:
                continue
            used.add(an)
            attrs.append(f"{an}{r.choice(['=', ' = '])}{self.attr_value()}")
        head = "<" + name + "".join(r.choice([" ", "\n ", "\t"]) + a for a in attrs) + \
            r.choice(["", " "])
        if depth > 3 or r.random() < 0.25:
            return head + "/>"
        body = []
        for _ in range(r.randint(0, 4)):
            k = r.random()
            if k < 0.35:
                body.append(self.element(depth + 1))
            elif k < 0.7:
                body.append(self.text())
            elif k < 0.8:
                body.append("<![CDATA[" + r.choice(["", "x<y&z", "]]", "a]b"]) + "]]>")
            elif k < 0.9:
                body.append("<!--" + r.choice(["", " c ", "-x"]) + "-->")
            else:
                body.append("<?pi" + r.choice(["", " data", "  more ?"]) + "?>")
        return head + ">" + "".join(body) + "</" + name + r.choice(["", " "]) + ">"

    def doctype(self):
        r = self.rng
        decls = []
        for i in range(r.randint(0, 4)):
            name = f"e{i}"
            value = r.choice(["plain", "a&amp;b", "&#60;b/&#62;", "<b>x</b>", "x&#9;y",
                              "&#38;#60;", "<!--c-->t", "", "\"in\""])
            if self.entities and r.random() < 0.3:
                value += f"&{r.choice(self.entities)};"
            q = "'" if '"' in value else '"'
            decls.append(f"<!ENTITY {name} {q}{value}{q}>")
            self.entities.append(name)
        if r.random() < 0.2:
            decls.append("<!-- in the subset -->")
        if r.random() < 0.1:
            decls.append("<?dpi x?>")
        subset = (" [" + "\n".join(decls) + "]") if decls or r.random() < 0.3 else ""
        return f"<!DOCTYPE {self.rng.choice(NAMES)}{subset}>"

    def document(self):
        r = self.rng
        out = []
        if r.random() < 0.4:
            out.append(r.choice(['<?xml version="1.0"?>', "<?xml version='1.0' encoding='UTF-8'?>",
                                 '<?xml version="1.0" standalone="yes" ?>']))
        if r.random() < 0.3:
            out.append(r.choice(["<!-- top -->", "<?top?>", "\n"]))
        if r.random() < 0.5:
            out.append(self.doctype())
        out.append(self.element(0))
        if r.random() < 0.3:
            out.append(r.choice(["<!-- end -->", "<?end x?>", "\n", " "]))
        return r.choice(["\n", "", "\r\n"]).join(out)


MUTATE = list("<>/=\"'&;#x:![]-? \t\n\rabpq")


def mutate(rng, text):
    chars = list(text)
    for _ in range(rng.randint(1, 3)):
        i = rng.randrange(len(chars) + 1)
        op = rng.random()
        if op < 0.35 and chars:
            del chars[min(i, len(chars) - 1)]
        elif op < 0.7:
            chars.insert(i, rng.choice(MUTATE))
        elif chars:
            chars[min(i, len(chars) - 1)] = rng.choice(MUTATE)
    return "".join(chars)
