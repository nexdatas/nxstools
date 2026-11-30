#   This file is part of nexdatas - Tango Server for NeXus data writer
#
#    Copyright (C) 2012-2026 DESY, Jan Kotanski <jkotan@mail.desy.de>
#
#    nexdatas is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    nexdatas is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with nexdatas.  If not, see <http://www.gnu.org/licenses/>.
#

""" validator of XML configurations of the NeXus Data Writer

The XML configurations, i.e. components, datasources and merged
configurations of the NeXus Configuration Server, are validated

* by the RELAX NG schema ``nxstools/schemas/nxsconfig.rng``, which
  describes the structure of the configurations,
* by checks which cannot be expressed by the schema, e.g. type names,
  required tags of the built-in datasources or ranks of dimensions.

The checks depend on the dialect, i.e. the program creating NeXus files
from the configuration:

* ``nexdatas`` -- the NeXus Data Writer (nxswriter),
* ``pninexus`` -- the XML builder of libpninexus (python-pninexus), which
  does not create elements filled during the scan, e.g. links with target
  datasources.
"""

import argparse
import os
import re
import sys

from lxml import etree

from . import nxsnxdl

#: (:obj:`str`) the RELAX NG schema of the XML configurations
SCHEMA = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "schemas", "nxsconfig.rng")

#: (:obj:`list` <:obj:`str`>) supported dialects
DIALECTS = ["nexdatas", "pninexus"]

#: (:obj:`set` <:obj:`str`>) type names of the NeXus Data Writer
NEXDATAS_TYPES = {
    "ISO8601", "NX_BOOLEAN", "NX_CHAR", "NX_DATE_TIME", "NX_FLOAT",
    "NX_FLOAT32", "NX_FLOAT64", "NX_INT", "NX_INT16", "NX_INT32",
    "NX_INT64", "NX_INT8", "NX_NUMBER", "NX_POSINT", "NX_UINT",
    "NX_UINT16", "NX_UINT32", "NX_UINT64", "NX_UINT8",
    "ascii", "bool", "bool_t", "ebool", "f32", "f64", "float32", "float64",
    "i16", "i32", "i64", "i8", "ibool", "int16", "int32", "int64", "int8",
    "str", "string", "ui16", "ui32", "ui64", "ui8", "uint16", "uint32",
    "uint64", "uint8",
}

#: (:obj:`set` <:obj:`str`>) type names of libpninexus
PNINEXUS_TYPES = {
    "ISO8601", "NX_BOOLEAN", "NX_CHAR", "NX_COMPLEX", "NX_COMPLEX128",
    "NX_COMPLEX32", "NX_COMPLEX64", "NX_DATE_TIME", "NX_FLOAT",
    "NX_FLOAT128", "NX_FLOAT32", "NX_FLOAT64", "NX_INT", "NX_INT16",
    "NX_INT32", "NX_INT64", "NX_INT8", "NX_NUMBER", "NX_POSINT", "NX_UINT",
    "NX_UINT16", "NX_UINT32", "NX_UINT64", "NX_UINT8",
    "ascii", "binary", "bool", "c128", "c32", "c64", "complex128",
    "complex32", "complex64", "ebool", "f128", "f32", "f64", "float128",
    "float32", "float64", "i16", "i32", "i64", "i8", "ibool", "int16",
    "int32", "int64", "int8", "none", "str", "string", "ui16", "ui32",
    "ui64", "ui8", "uint16", "uint32", "uint64", "uint8",
}

#: (:obj:`dict` <:obj:`str`, :obj:`list` <:obj:`str`>>) required tags
#:    of the built-in datasources
DATASOURCE_TAGS = {
    "CLIENT": ["record"],
    "TANGO": ["device", "record"],
    "DB": ["database", "query"],
    "PYEVAL": ["result"],
}

#: (:obj:`re.Pattern`) placeholders of the Configuration Server and nxscreate
PLACEHOLDER = re.compile(r"\$(datasources|var|components)\.|\$\(")


class Message(object):
    """ validation message """

    def __init__(self, level, line, text):
        """ constructor

        :param level: message level, i.e. ``error`` or ``warning``
        :type level: :obj:`str`
        :param line: line number or None
        :type line: :obj:`int`
        :param text: message text
        :type text: :obj:`str`
        """
        #: (:obj:`str`) message level, i.e. ``error`` or ``warning``
        self.level = level
        #: (:obj:`int`) line number or None
        self.line = line
        #: (:obj:`str`) message text
        self.text = text

    def __str__(self):
        if self.line:
            return "%s: line %s: %s" % (self.level, self.line, self.text)
        return "%s: %s" % (self.level, self.text)

    def __repr__(self):
        return "Message(%r, %r, %r)" % (self.level, self.line, self.text)


_SCHEMA = None


def schema():
    """ provides the RELAX NG schema

    :returns: compiled schema
    :rtype: :class:`lxml.etree.RelaxNG`
    """
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = etree.RelaxNG(etree.parse(SCHEMA))
    return _SCHEMA


def _has_placeholder(value):
    return bool(value) and "$" in value


def _text(element):
    """ the own text of an element without the text of its children """
    return "".join(element.xpath("text()"))


def _check_types(root, dialect, messages):
    types = PNINEXUS_TYPES if dialect == "pninexus" else NEXDATAS_TYPES
    for element in root.iter("field", "attribute", "vds"):
        tp = element.get("type")
        if tp is None or _has_placeholder(tp):
            continue
        if tp not in types:
            messages.append(Message(
                "error", element.sourceline,
                "unknown type '%s' of %s '%s' for the %s dialect"
                % (tp, element.tag, element.get("name"), dialect)))


def _check_datasources(root, messages):
    for element in root.iter("datasource"):
        dstype = element.get("type")
        if dstype is None or _has_placeholder(dstype):
            continue
        if dstype not in DATASOURCE_TAGS:
            # external datasources registered via JSON
            continue
        tags = [child.tag for child in element
                if isinstance(child.tag, str)]
        for tag in DATASOURCE_TAGS[dstype]:
            if tag not in tags:
                messages.append(Message(
                    "error", element.sourceline,
                    "%s datasource '%s' without the <%s> tag"
                    % (dstype, element.get("name") or "", tag)))
        if dstype != "PYEVAL" and "datasource" in tags:
            messages.append(Message(
                "error", element.sourceline,
                "%s datasource '%s' with nested datasources, "
                "only PYEVAL datasources can contain them"
                % (dstype, element.get("name") or "")))
        if dstype == "PYEVAL":
            for child in element.iter("datasource"):
                if child is not element and child.getparent() is element \
                   and not child.get("name"):
                    messages.append(Message(
                        "error", child.sourceline,
                        "datasource of the PYEVAL datasource '%s' "
                        "without a name" % (element.get("name") or "")))


def _check_dimensions(root, messages):
    for element in root.iter("dimensions", "chunk", "selection"):
        rank = element.get("rank")
        if element.tag == "selection":
            children = [child for child in element
                        if child.tag in ("slab", "slice")]
        else:
            children = [child for child in element if child.tag == "dim"]
        indices = [child.get("index") for child in children]
        if any(_has_placeholder(idx) for idx in indices) or \
           _has_placeholder(rank):
            continue
        try:
            values = [int(idx) for idx in indices]
        except (TypeError, ValueError):
            continue
        if len(set(values)) != len(values):
            messages.append(Message(
                "error", element.sourceline,
                "<%s> with repeated indices %s" % (element.tag, values)))
        if rank is not None and children and element.tag != "selection":
            try:
                nrank = int(rank)
            except ValueError:
                continue
            if nrank != len(children):
                messages.append(Message(
                    "error", element.sourceline,
                    "<%s> of rank %s with %s <dim> tags"
                    % (element.tag, nrank, len(children))))


def _check_strategies(root, messages):
    for element in root.iter("strategy"):
        parent = element.getparent()
        if parent is not None and parent.tag in ("field", "attribute") and \
           element.get("mode") == "STEP" and \
           parent.find("datasource") is None and \
           "$datasources." not in _text(parent):
            messages.append(Message(
                "warning", element.sourceline,
                "STEP strategy of %s '%s' without a datasource"
                % (parent.tag, parent.get("name"))))


def _check_placeholders(root, messages):
    """ placeholders which should be substituted in merged configurations
    """
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        values = [element.text or "", element.tail or ""]
        values.extend(element.attrib.values())
        for value in values:
            match = PLACEHOLDER.search(value)
            if match:
                messages.append(Message(
                    "error", element.sourceline,
                    "placeholder '%s' in <%s> is not substituted"
                    % (value.strip()[:60], element.tag)))
                break


def _check_pninexus(root, messages):
    """ elements which are not created by libpninexus """
    for element in root.iter("link"):
        if element.find("datasource") is not None:
            messages.append(Message(
                "warning", element.sourceline,
                "link '%s' with a target datasource is not created by "
                "pninexus but reported as skipped" % element.get("name")))
    for element in root.iter("vds"):
        for mapping in element.iter("map"):
            if mapping.find(".//datasource") is not None or \
               "$datasources." in "".join(mapping.itertext()):
                messages.append(Message(
                    "warning", element.sourceline,
                    "vds '%s' with maps filled during the scan is not "
                    "created by pninexus but reported as skipped"
                    % element.get("name")))
                break


def validate(xml, dialect="nexdatas", strict=False, nxdl=None):
    """ validates an XML configuration

    :param xml: XML configuration
    :type xml: :obj:`str` or :obj:`bytes`
    :param dialect: dialect, i.e. ``nexdatas`` or ``pninexus``
    :type dialect: :obj:`str`
    :param strict: check merged configurations, i.e. placeholders of the
                   Configuration Server have to be substituted
    :type strict: :obj:`bool`
    :param nxdl: NeXus base classes, see :func:`nxstools.nxsnxdl.load`,
                 to check groups and fields against them
    :type nxdl: :class:`nxstools.nxsnxdl.Definitions`
    :returns: validation messages, sorted by lines
    :rtype: :obj:`list` <:class:`Message`>
    """
    if dialect not in DIALECTS:
        raise ValueError("Unknown dialect '%s', use one of %s"
                         % (dialect, DIALECTS))
    if isinstance(xml, str):
        xml = xml.encode("utf-8")
    messages = []
    try:
        root = etree.fromstring(
            xml, parser=etree.XMLParser(collect_ids=False))
    except etree.XMLSyntaxError as e:
        return [Message("error", getattr(e, "lineno", None), str(e))]

    rng = schema()
    if not rng.validate(root):
        for error in rng.error_log:
            messages.append(Message("error", error.line, error.message))

    _check_types(root, dialect, messages)
    _check_datasources(root, messages)
    _check_dimensions(root, messages)
    _check_strategies(root, messages)
    if strict:
        _check_placeholders(root, messages)
    if dialect == "pninexus":
        _check_pninexus(root, messages)
    if nxdl is not None:
        for line, text in nxsnxdl.check(root, nxdl):
            messages.append(Message("warning", line, text))
    return sorted(messages, key=lambda msg: (msg.line or 0))


def is_valid(xml, dialect="nexdatas", strict=False, nxdl=None):
    """ checks if an XML configuration is valid, i.e. without errors

    :param xml: XML configuration
    :type xml: :obj:`str` or :obj:`bytes`
    :param dialect: dialect, i.e. ``nexdatas`` or ``pninexus``
    :type dialect: :obj:`str`
    :param strict: check merged configurations
    :type strict: :obj:`bool`
    :param nxdl: NeXus base classes
    :type nxdl: :class:`nxstools.nxsnxdl.Definitions`
    :returns: True if there are no errors
    :rtype: :obj:`bool`
    """
    return not any(msg.level == "error"
                   for msg in validate(xml, dialect, strict, nxdl))


def main():
    """ the main program function
    """
    parser = argparse.ArgumentParser(
        prog="nxsvalidate",
        description="Validates XML configurations of the NeXus Data "
        "Writer, i.e. components, datasources and merged configurations.",
        epilog="examples:\n"
        "  nxsvalidate mycomponent.xml mydatasource.xml\n"
        "  nxsvalidate --strict --dialect pninexus configuration.xml\n"
        "  nxsconfig merge mycomponent | nxsvalidate --strict -\n"
        "  nxsvalidate --nexus mycomponent.xml\n"
        "  nxsvalidate --nxdl ~/definitions mycomponent.xml",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "files", nargs="+", metavar="file",
        help="XML files, '-' for the standard input")
    parser.add_argument(
        "-d", "--dialect", choices=DIALECTS, default="nexdatas",
        help="program creating the files: nexdatas, i.e. the NeXus Data "
        "Writer (default), or pninexus")
    parser.add_argument(
        "-s", "--strict", action="store_true", default=False,
        help="merged configuration, i.e. placeholders like "
        "$datasources.name have to be substituted")
    parser.add_argument(
        "-q", "--quiet", action="store_true", default=False,
        help="print only errors")
    parser.add_argument(
        "-n", "--nexus", action="store_true", default=False,
        help="check groups and fields against the NeXus base classes "
        "(warnings), downloaded on the first use into the cache")
    parser.add_argument(
        "--nxdl", metavar="DIR", default=None,
        help="directory of the NeXus definitions, e.g. a checkout of "
        "https://github.com/nexusformat/definitions, implies --nexus")
    parser.add_argument(
        "--nxdl-version", metavar="VERSION",
        default=nxsnxdl.DEFAULT_VERSION,
        help="release of the NeXus definitions (default: %(default)s)")
    parser.add_argument(
        "--nxdl-cache", metavar="DIR", default=None,
        help="cache directory of the NeXus definitions "
        "(default: %s)" % nxsnxdl.cache_dir())
    options = parser.parse_args()

    nxdl = None
    if options.nexus or options.nxdl:
        try:
            nxdl = nxsnxdl.load(options.nxdl, options.nxdl_version,
                                options.nxdl_cache, log=sys.stderr)
        except Exception as e:
            sys.stderr.write("error: NeXus definitions: %s\n" % str(e))
            sys.exit(2)

    nerrors = 0
    for name in options.files:
        try:
            if name == "-":
                xml = sys.stdin.buffer.read()
                name = "<stdin>"
            else:
                with open(name, "rb") as fl:
                    xml = fl.read()
        except OSError as e:
            sys.stderr.write("%s: error: %s\n" % (name, str(e)))
            nerrors += 1
            continue
        messages = validate(xml, options.dialect, options.strict, nxdl)
        errors = [msg for msg in messages if msg.level == "error"]
        nerrors += len(errors)
        for msg in messages:
            if options.quiet and msg.level != "error":
                continue
            print("%s: %s" % (name, msg))
        if not options.quiet and not errors:
            print("%s: valid" % name)
    sys.exit(1 if nerrors else 0)


if __name__ == "__main__":
    main()
