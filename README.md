# xmlwell

An XML 1.0 parser with namespaces in pure Python, written from the W3C recommendations with no
XML libraries. The goal is a non-validating parser that accepts and rejects exactly what expat
does and reports the same events, then DTD support, a W3C conformance suite run, and XPath 1.0
on top. expat (Python's `pyexpat`) is only the test oracle.

## Status

Early scaffold. Done so far: the well-formedness parser with namespaces.

- The XML declaration (version, encoding name and standalone, in order), comments, processing
  instructions, CDATA sections, character data with the `]]>` rule, and line-end handling.
- Start, end and empty element tags, attributes with value normalization, duplicate checks,
  character references with the legal character rules, and the five predefined entities.
- A DOCTYPE with an external ID and an internal subset with general and parameter entity
  declarations, comments and PIs. Internal entities expand in content (including markup,
  which must be balanced inside the entity) and in attribute values, with recursion checks.
  References to external and unparsed entities behave like expat with no external handler.
- Namespaces in XML 1.0: default and prefixed bindings, scoping, the reserved `xml` and
  `xmlns` rules, unbound prefixes, names with more than one colon, and duplicate attributes
  after expansion.
- Tests: random documents (entities, namespaces, CDATA, comments, PIs, CRLF) and random
  mutations of them, compared with expat event by event, or both must reject the text. A
  longer run of 80,000 documents found no difference.

Parameter entity references and element, attribute list and notation declarations raise
`NotImplementedError` for now.

## Planned milestones

1. Parameter entities in the internal subset, and element, attribute list and notation
   declarations, including attribute defaults and normalization for non-CDATA types.
2. Input as bytes in UTF-8, UTF-16 and ISO-8859-1 with BOM and encoding detection, and a
   streaming (push) API that takes the document in chunks.
3. A run of the W3C XML conformance test suite (not-wf, valid and invalid cases for a
   non-validating parser), with a page of results per test group.
4. A tree API and a serializer, with canonical XML output for round trip checks.
5. XPath 1.0 over the tree, with results checked against Chrome's `document.evaluate`.

## Success bar

Zero differences from expat on 1,000,000 random and mutated documents. Every not-wf and valid
case in the W3C suite that applies to a non-validating parser gives the right answer. XPath
results match Chrome on 5,000 random expressions.

## Development

```bash
pip install -e .[dev]
pytest
```
