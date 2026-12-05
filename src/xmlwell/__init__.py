"""xmlwell: an XML 1.0 parser with namespaces, written from the W3C specifications."""

from .parser import XML_NS, XMLNS_NS, XMLSyntaxError, parse

__all__ = ["XML_NS", "XMLNS_NS", "XMLSyntaxError", "parse"]
