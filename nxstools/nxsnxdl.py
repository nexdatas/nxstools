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

""" NeXus base classes for validating XML configurations

The base classes are read from the NXDL files of the NeXus definitions,
https://github.com/nexusformat/definitions, i.e. from a local checkout or
from a release downloaded into a cache directory on the first use.

The checks report warnings, as base classes are not exhaustive:

* unknown base classes,
* child groups which are not defined in the base class of their parent,
* fields which are not defined in the base class of their group,
* types of fields which do not fit the NXDL types,
* static values of fields which are not in their enumerations,
* deprecated base classes, groups and fields.
"""

import json
import os
import re
import sys
import tarfile
import urllib.request

from lxml import etree

#: (:obj:`str`) default release of the NeXus definitions
DEFAULT_VERSION = "v2026.01"

#: (:obj:`str`) GitHub repository of the NeXus definitions
REPOSITORY = "nexusformat/definitions"

#: (:obj:`str`) namespace of NXDL files
NXDL_NS = "http://definition.nexusformat.org/nxdl/3.1"

#: child groups accepted although not listed in the base classes,
#: i.e. NXinstrument is the collection of the instrument components
#: but it does not list all subclasses of NXcomponent,
#: e.g. NXelectronanalyzer, NXpinhole or NXslit
IMPLICIT_GROUPS = {
    "NXinstrument": ("NXcomponent",),
}

#: (:obj:`dict` <:obj:`str`, :obj:`set` <:obj:`str`>>) type families
#:    of the configuration types
TYPE_FAMILIES = {
    "char": {"NX_CHAR", "NX_DATE_TIME", "ISO8601", "str", "string",
             "ascii"},
    "bool": {"NX_BOOLEAN", "bool", "bool_t", "ebool", "ibool"},
    "float": {"NX_FLOAT", "NX_FLOAT32", "NX_FLOAT64", "NX_FLOAT128",
              "float32", "float64", "float128", "f32", "f64", "f128"},
    "int": {"NX_INT", "NX_INT8", "NX_INT16", "NX_INT32", "NX_INT64",
            "NX_UINT", "NX_UINT8", "NX_UINT16", "NX_UINT32", "NX_UINT64",
            "NX_POSINT", "int8", "int16", "int32", "int64", "uint8",
            "uint16", "uint32", "uint64", "i8", "i16", "i32", "i64",
            "ui8", "ui16", "ui32", "ui64"},
    "complex": {"NX_COMPLEX", "NX_COMPLEX32", "NX_COMPLEX64",
                "NX_COMPLEX128", "complex32", "complex64", "complex128",
                "c32", "c64", "c128"},
    "number": {"NX_NUMBER"},
}

#: (:obj:`dict` <:obj:`str`, :obj:`set` <:obj:`str`>>) type families
#:    allowed for the NXDL types
NXDL_TYPES = {
    "NX_CHAR": {"char"},
    "NX_DATE_TIME": {"char"},
    "NX_BOOLEAN": {"bool"},
    "NX_FLOAT": {"float", "number"},
    "NX_INT": {"int", "number"},
    "NX_UINT": {"int", "number"},
    "NX_POSINT": {"int", "number"},
    "NX_NUMBER": {"int", "float", "number", "complex", "bool"},
    "NX_COMPLEX": {"complex", "number"},
    "NX_BINARY": {"int"},
    "NX_CHAR_OR_NUMBER": {"char", "int", "float", "number", "complex",
                          "bool"},
}


def type_family(tp):
    """ provides the type family of a configuration type

    :param tp: type name, e.g. ``NX_FLOAT64``
    :type tp: :obj:`str`
    :returns: type family or None
    :rtype: :obj:`str`
    """
    for family, names in TYPE_FAMILIES.items():
        if tp in names:
            return family
    return None


class Item(object):
    """ field or group of an NXDL base class """

    def __init__(self, name, nametype=None, tp=None, deprecated=None,
                 enumeration=None):
        """ constructor

        :param name: item name, i.e. a name of a field or of a group
        :type name: :obj:`str`
        :param nametype: name type, i.e. ``specified``, ``any`` or
                         ``partial``
        :type nametype: :obj:`str`
        :param tp: NXDL type
        :type tp: :obj:`str`
        :param deprecated: deprecation message
        :type deprecated: :obj:`str`
        :param enumeration: allowed values
        :type enumeration: :obj:`list` <:obj:`str`>
        """
        self.name = name or ""
        self.type = tp
        self.deprecated = deprecated
        self.enumeration = enumeration
        if nametype is None:
            # older definitions: upper-case parts of names are free
            nametype = "partial" if re.search("[A-Z]", self.name) \
                else "specified"
        self.nametype = nametype
        self.__pattern = None
        if nametype == "partial":
            parts = re.split("([A-Z][A-Z0-9]*)", self.name)
            self.__pattern = re.compile("^" + "".join(
                ".*" if re.match("[A-Z]", part) else re.escape(part)
                for part in parts) + "$")

    def matches(self, name):
        """ checks if the item matches a name

        :param name: name
        :type name: :obj:`str`
        :returns: True if the name matches
        :rtype: :obj:`bool`
        """
        if self.nametype == "any":
            return True
        if self.nametype == "partial":
            return bool(self.__pattern.match(name))
        return name == self.name


class BaseClass(object):
    """ NXDL base class """

    def __init__(self, name):
        """ constructor

        :param name: class name, e.g. ``NXdetector``
        :type name: :obj:`str`
        """
        self.name = name
        self.extends = None
        self.deprecated = None
        self.fields = []
        self.groups = []
        self.ignore_groups = False
        self.ignore_fields = False


def _localname(element):
    return etree.QName(element).localname


def _children(element, name):
    return [child for child in element
            if isinstance(child.tag, str) and _localname(child) == name]


def parse_nxdl(filename):
    """ reads a base class from an NXDL file

    :param filename: NXDL file name
    :type filename: :obj:`str`
    :returns: base class
    :rtype: :class:`BaseClass`
    """
    root = etree.parse(filename).getroot()
    cls = BaseClass(root.get("name"))
    cls.extends = root.get("extends")
    cls.deprecated = root.get("deprecated")
    cls.ignore_groups = root.get("ignoreExtraGroups") == "true"
    cls.ignore_fields = root.get("ignoreExtraFields") == "true"
    containers = [root] + _children(root, "choice")
    for container in containers:
        for field in _children(container, "field"):
            enumeration = None
            for enum in _children(field, "enumeration"):
                enumeration = [item.get("value")
                               for item in _children(enum, "item")]
            cls.fields.append(Item(
                field.get("name"), field.get("nameType"), field.get("type"),
                field.get("deprecated"), enumeration))
        for group in _children(container, "group"):
            cls.groups.append(Item(
                group.get("name"), group.get("nameType") or "any",
                group.get("type"), group.get("deprecated")))
    return cls


class Definitions(object):
    """ NXDL base classes of the NeXus definitions """

    def __init__(self, path):
        """ constructor

        :param path: directory of the NeXus definitions, i.e. with
                     the ``base_classes`` subdirectory, or the directory
                     of the base classes
        :type path: :obj:`str`
        """
        base = os.path.join(path, "base_classes")
        if not os.path.isdir(base):
            base = path
        names = [name for name in os.listdir(base)
                 if name.endswith(".nxdl.xml")] \
            if os.path.isdir(base) else []
        if not names:
            raise ValueError(
                "No NXDL base classes found in '%s'" % path)
        #: (:obj:`str`) directory of the base classes
        self.path = base
        #: (:obj:`dict` <:obj:`str`, :class:`BaseClass`>) base classes
        self.classes = {}
        for name in names:
            cls = parse_nxdl(os.path.join(base, name))
            self.classes[cls.name] = cls
        self.__resolved = {}

    def __contains__(self, name):
        return name in self.classes

    def resolve(self, name):
        """ provides a base class with the items of its parent classes

        :param name: class name, e.g. ``NXdetector``
        :type name: :obj:`str`
        :returns: base class or None
        :rtype: :class:`BaseClass`
        """
        if name in self.__resolved:
            return self.__resolved[name]
        cls = self.classes.get(name)
        if cls is None:
            return None
        resolved = BaseClass(name)
        resolved.deprecated = cls.deprecated
        resolved.fields = list(cls.fields)
        resolved.groups = list(cls.groups)
        resolved.ignore_groups = cls.ignore_groups
        resolved.ignore_fields = cls.ignore_fields
        self.__resolved[name] = resolved
        if cls.extends and cls.extends != name:
            parent = self.resolve(cls.extends)
            if parent is not None:
                resolved.fields.extend(parent.fields)
                resolved.groups.extend(parent.groups)
        return resolved

    def find_field(self, cls, name):
        """ finds a field of a base class

        Fields with specified names are preferred.

        :param cls: base class
        :type cls: :class:`BaseClass`
        :param name: field name
        :type name: :obj:`str`
        :returns: field or None
        :rtype: :class:`Item`
        """
        found = [field for field in cls.fields if field.matches(name)]
        for field in found:
            if field.nametype == "specified":
                return field
        return found[0] if found else None

    def has_group(self, cls, tp):
        """ checks if a base class defines a child group of a type

        :param cls: base class
        :type cls: :class:`BaseClass`
        :param tp: group type, e.g. ``NXdetector``
        :type tp: :obj:`str`
        Subclasses of the defined group types are accepted as well, e.g.
        an NXelectron_detector for an NXdetector, as well as the
        subclasses of :data:`IMPLICIT_GROUPS`, e.g. an NXslit
        for an NXinstrument.

        :returns: the group or None
        :rtype: :class:`Item`
        """
        implicit = IMPLICIT_GROUPS.get(cls.name, ())
        seen = set()
        while tp and tp not in seen and tp != "NXobject":
            seen.add(tp)
            for group in cls.groups:
                if group.type == tp:
                    return group
            if tp in implicit:
                return Item("", tp=tp)
            child = self.classes.get(tp)
            tp = child.extends if child is not None else None
        return None


def cache_dir():
    """ provides the default cache directory of the NeXus definitions

    :returns: cache directory
    :rtype: :obj:`str`
    """
    base = os.environ.get("XDG_CACHE_HOME") or \
        os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "nxstools", "nxdl")


def _urlopen(url):
    request = urllib.request.Request(
        url, headers={"User-Agent": "nxstools"})
    return urllib.request.urlopen(request, timeout=60)


def _download_files(version, target):
    """ downloads the base classes file by file """
    url = "https://api.github.com/repos/%s/contents/base_classes?ref=%s" \
        % (REPOSITORY, version)
    with _urlopen(url) as response:
        entries = json.load(response)
    names = [entry["name"] for entry in entries
             if entry.get("name", "").endswith(".nxdl.xml")]
    if not names:
        raise ValueError("No base classes in the NeXus definitions %s"
                         % version)
    for name in names:
        url = "https://raw.githubusercontent.com/%s/%s/base_classes/%s" \
            % (REPOSITORY, version, name)
        with _urlopen(url) as response:
            data = response.read()
        with open(os.path.join(target, os.path.basename(name)), "wb") as fl:
            fl.write(data)


def extract_base_classes(fileobj, target):
    """ extracts NXDL base classes from a release archive stream

    Only ``*/base_classes/*.nxdl.xml`` files are extracted, i.e. without
    their directories.

    :param fileobj: gzipped tar archive
    :type fileobj: :obj:`file`
    :param target: target directory
    :type target: :obj:`str`
    :returns: number of extracted files
    :rtype: :obj:`int`
    """
    count = 0
    with tarfile.open(fileobj=fileobj, mode="r|gz") as tar:
        for member in tar:
            parts = member.name.split("/")
            if not member.isfile() or len(parts) < 2 or \
               parts[-2] != "base_classes" or \
               not parts[-1].endswith(".nxdl.xml"):
                continue
            data = tar.extractfile(member).read()
            with open(os.path.join(target, os.path.basename(parts[-1])),
                      "wb") as fl:
                fl.write(data)
            count += 1
    return count


def _download_archive(version, target):
    """ downloads the base classes from the release archive """
    url = "https://codeload.github.com/%s/tar.gz/refs/tags/%s" \
        % (REPOSITORY, version)
    with _urlopen(url) as response:
        if not extract_base_classes(response, target):
            raise ValueError("No base classes in the NeXus definitions %s"
                             % version)


def download(version=DEFAULT_VERSION, cache=None, log=None):
    """ downloads the base classes of a release of the NeXus definitions

    :param version: release tag, e.g. ``v2026.01``
    :type version: :obj:`str`
    :param cache: cache directory
    :type cache: :obj:`str`
    :param log: stream for progress messages
    :type log: :obj:`file`
    :returns: directory with the base classes
    :rtype: :obj:`str`
    """
    target = os.path.join(cache or cache_dir(), version, "base_classes")
    tmp = target + ".part"
    os.makedirs(tmp, exist_ok=True)
    if log:
        log.write("Downloading the NeXus definitions %s into %s\n"
                  % (version, target))
    try:
        _download_files(version, tmp)
    except Exception:
        # e.g. a rate limit of the GitHub API
        for name in os.listdir(tmp):
            os.remove(os.path.join(tmp, name))
        _download_archive(version, tmp)
    if os.path.isdir(target):
        for name in os.listdir(target):
            os.remove(os.path.join(target, name))
        os.rmdir(target)
    os.rename(tmp, target)
    return target


def load(path=None, version=DEFAULT_VERSION, cache=None, log=None):
    """ loads the NeXus base classes

    :param path: directory of the NeXus definitions, i.e. a local checkout,
                 otherwise a release in the cache directory is used and
                 downloaded if missing
    :type path: :obj:`str`
    :param version: release tag of the NeXus definitions
    :type version: :obj:`str`
    :param cache: cache directory
    :type cache: :obj:`str`
    :param log: stream for progress messages
    :type log: :obj:`file`
    :returns: base classes
    :rtype: :class:`Definitions`
    """
    if path:
        return Definitions(path)
    target = os.path.join(cache or cache_dir(), version, "base_classes")
    if not os.path.isdir(target) or not os.listdir(target):
        target = download(version, cache, log)
    return Definitions(target)


def _has_placeholder(value):
    return bool(value) and "$" in value


def _static_value(element):
    """ provides a static value of a field or None """
    if any(_localname(child) == "datasource" for child in element
           if isinstance(child.tag, str)):
        return None
    value = "".join(element.xpath("text()")).strip()
    if not value or _has_placeholder(value):
        return None
    return value


def check(root, definitions):
    """ checks an XML configuration against the NeXus base classes

    :param root: root element of the XML configuration
    :type root: :class:`lxml.etree._Element`
    :param definitions: NeXus base classes
    :type definitions: :class:`Definitions`
    :returns: warnings, i.e. (line, text) tuples
    :rtype: :obj:`list` <(:obj:`int`, :obj:`str`)>
    """
    warnings = []

    def check_group(element, parent_class):
        tp = element.get("type")
        name = element.get("name") or (tp[2:] if tp else "")
        if not tp or _has_placeholder(tp):
            return
        cls = definitions.resolve(tp)
        if cls is None:
            warnings.append((element.sourceline,
                             "unknown NeXus base class '%s' of group '%s'"
                             % (tp, name)))
        else:
            if cls.deprecated:
                warnings.append((element.sourceline,
                                 "deprecated base class %s: %s"
                                 % (tp, " ".join(cls.deprecated.split()))))
        if parent_class is not None and not parent_class.ignore_groups:
            group = definitions.has_group(parent_class, tp)
            if group is None and cls is not None:
                warnings.append((element.sourceline,
                                 "group '%s' of type %s is not defined in %s"
                                 % (name, tp, parent_class.name)))
            elif group is not None and group.deprecated:
                warnings.append((element.sourceline,
                                 "deprecated group '%s' of type %s in %s: %s"
                                 % (name, tp, parent_class.name,
                                    " ".join(group.deprecated.split()))))
        for child in element:
            if not isinstance(child.tag, str):
                continue
            if child.tag == "group":
                check_group(child, cls)
            elif child.tag in ("field", "vds") and cls is not None:
                check_field(child, cls)

    def check_field(element, cls):
        name = element.get("name")
        if not name or _has_placeholder(name):
            return
        field = definitions.find_field(cls, name)
        if field is None:
            if not cls.ignore_fields:
                warnings.append((element.sourceline,
                                 "field '%s' is not defined in %s"
                                 % (name, cls.name)))
            return
        if field.deprecated:
            warnings.append((element.sourceline,
                             "deprecated field '%s' in %s: %s"
                             % (name, cls.name,
                                " ".join(field.deprecated.split()))))
        tp = element.get("type")
        if tp and field.type and not _has_placeholder(tp):
            family = type_family(tp)
            allowed = NXDL_TYPES.get(field.type)
            if family and allowed and family not in allowed:
                warnings.append((element.sourceline,
                                 "type %s of field '%s' does not fit %s "
                                 "of %s" % (tp, name, field.type, cls.name)))
        if field.enumeration:
            value = _static_value(element)
            if value is not None and value not in field.enumeration:
                warnings.append((element.sourceline,
                                 "value '%s' of field '%s' is not one of "
                                 "%s" % (value, name,
                                         ", ".join(field.enumeration))))

    root_class = definitions.resolve("NXroot")
    if root.tag == "group":
        check_group(root, None)
    else:
        for child in root:
            if isinstance(child.tag, str) and child.tag == "group":
                check_group(child, root_class)
    return warnings


if __name__ == "__main__":
    defs = load(sys.argv[1] if len(sys.argv) > 1 else None, log=sys.stderr)
    print("%s base classes in %s" % (len(defs.classes), defs.path))
