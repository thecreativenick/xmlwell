import random

import pyexpat
import pytest

from gen import Gen, expat_events, mutate
from xmlwell import XML_NS, XMLSyntaxError, parse


def outcome(fn, text):
    try:
        return fn(text)
    except (XMLSyntaxError, pyexpat.ExpatError):
        return "error"


def check(text):
    assert outcome(parse, text) == outcome(expat_events, text), repr(text)


@pytest.mark.parametrize("seed", range(40))
def test_random_documents(seed):
    rng = random.Random(seed)
    for _ in range(50):
        check(Gen(rng).document())


@pytest.mark.parametrize("seed", range(40))
def test_mutated_documents(seed):
    rng = random.Random(5000 + seed)
    for _ in range(100):
        check(mutate(rng, Gen(rng).document()))


CASES = [
    '<?xml version="1.10"?><a/>', '<?xml version="1.x"?><a/>', '<?xml version="1.0" foo="x"?><a/>',
    '<?xml version="1.0" standalone="yes" encoding="u"?><a/>', ' <?xml version="1.0"?><a/>',
    '<?xml encoding="u"?><a/>', '<?xml version="1.0" encoding="-u"?><a/>', "<?xml-foo?><a/>",
    "<?XmL x?><a/>", "<?a:b x?><a/>", "<a:b:c xmlns:a='u'/>", "<a xmlns:p=''/>",
    "<a b='1' c='2' b='3'/>", "<a>&e;</a>", '<!DOCTYPE a SYSTEM "x"><a>&e;</a>',
    '<!DOCTYPE a [<!ENTITY e SYSTEM "x">]><a>&e;</a>',
    '<!DOCTYPE a [<!ENTITY e SYSTEM "x">]><a b="&e;"/>',
    '<!DOCTYPE a [<!ENTITY e SYSTEM "x" NDATA n>]><a>&e;</a>',
    '<!DOCTYPE a [<!ENTITY e "<b>">]><a>&e;</b></a>', "<a>]]></a>", "<a>x\r\ny\rz</a>",
    '<a b="x\ty&#9;z&#13;"/>', "<?pi   data  ?><a/>",
    '<!DOCTYPE a [<!ENTITY e "x"><!ENTITY e "y">]><a>&e;</a>',
    '<!DOCTYPE a [<!ENTITY e "&f;"><!ENTITY f "&e;">]><a>&e;</a>',
    '<!DOCTYPE a [<!ENTITY e "&f;">]><a/>', '<!DOCTYPE a [<!ENTITY e "&f;">]><a>&e;</a>',
    '<!DOCTYPE a [ <!ENTITY e "%p;">]><a/>', "<a xml:lang='en'/>", "<x:a/>",
    f"<a xmlns:x='{XML_NS}'/>", "<a xmlns:xml='u'/>", "<a xmlns:xmlns='u'/>",
    "<a xmlns:p='u' xmlns:q='u' p:x='1' q:x='2'/>", "<a xmlns='u'><b xmlns=''/></a>",
    "<a><!-- a--b --></a>", "<a><!-- a ---></a>", "<a><![CDATA[x]]y]]></a>",
    "<a b='&lt;&#60;'/>", '<!DOCTYPE a [<!ENTITY e "&#60;">]><a b="&e;"/>',
    '<!DOCTYPE a [<!ENTITY lt "&#38;#60;">]><a>&lt;</a>', "<a>&#0;</a>", "<a>&#xD800;</a>",
    "<a>&#x110000;</a>", "<a>&#xFFFE;</a>", "<a>&#x1F600;</a>", "<a/><b/>", "", "<a>",
    "<a></b>", "<a/> <!--c--> <?p?>", '<!DOCTYPE a><!DOCTYPE a><a/>', "<a>\x01</a>",
    "</a>", "<!--x--></a>",  # an end tag before any root element once crashed the parser
]


@pytest.mark.parametrize("text", CASES)
def test_cases(text):
    check(text)


def test_events():
    doc = ('<?xml version="1.0"?>\n<!DOCTYPE r [<!ENTITY who "<b>world</b>">]>'
           '<r xmlns="urn:r" xmlns:p="urn:p" p:id="1" plain=" a\nb ">'
           'hi &who;<![CDATA[<raw>]]><!--c--><?go now?></r>')
    assert parse(doc) == [
        ("start", "urn:r}r", ["urn:p}id", "1", "plain", " a b "]),
        ("text", "hi "),
        ("start", "urn:r}b", []), ("text", "world"), ("end", "urn:r}b"),
        ("text", "<raw>"), ("comment", "c"), ("pi", "go", "now"),
        ("end", "urn:r}r"),
    ]


def test_error_position():
    with pytest.raises(XMLSyntaxError) as e:
        parse("<a>\n  <b></c>\n</a>")
    assert e.value.line == 2
