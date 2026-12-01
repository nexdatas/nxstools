#!/usr/bin/env python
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
# \package test nexdatas
# \file NXSNXDL_test.py
# unittests for checks of XML configurations against NeXus base classes
#
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

from lxml import etree

from nxstools import nxsnxdl
from nxstools.nxsvalidator import validate, is_valid

NS = 'xmlns="http://definition.nexusformat.org/nxdl/3.1"'

#: small NXDL fixture set
CLASSES = {
    "NXobject": '<definition %s name="NXobject" type="group"/>' % NS,
    "NXroot": '<definition %s name="NXroot" type="group" '
    'extends="NXobject"><group type="NXentry"/></definition>' % NS,
    "NXentry": '<definition %s name="NXentry" type="group" '
    'extends="NXobject"><field name="title"/>'
    '<field name="start_time" type="NX_DATE_TIME"/>'
    '<group type="NXinstrument"/><group type="NXdata"/>'
    '<group type="NXcollection"/><group type="NXsample"/>'
    '<group type="NXold"/></definition>' % NS,
    "NXinstrument": '<definition %s name="NXinstrument" type="group" '
    'extends="NXobject"><group type="NXdetector"/></definition>' % NS,
    "NXcomponent": '<definition %s name="NXcomponent" type="group" '
    'extends="NXobject"><field name="depends_on" type="NX_CHAR"/>'
    '</definition>' % NS,
    "NXdetector": '<definition %s name="NXdetector" type="group" '
    'extends="NXcomponent">'
    '<field name="distance" type="NX_FLOAT"/>'
    '<field name="x_pixel_size" type="NX_FLOAT"/>'
    '<field name="old_field" deprecated="use distance"/>'
    '<field name="type"><enumeration><item value="CCD"/>'
    '<item value="pixel"/></enumeration></field>'
    '</definition>' % NS,
    "NXelectron_detector": '<definition %s name="NXelectron_detector" '
    'type="group" extends="NXdetector"/>' % NS,
    "NXslit": '<definition %s name="NXslit" type="group" '
    'extends="NXcomponent"/>' % NS,
    "NXmonitor": '<definition %s name="NXmonitor" type="group" '
    'extends="NXobject"/>' % NS,
    "NXdata": '<definition %s name="NXdata" type="group" '
    'extends="NXobject" ignoreExtraFields="true">'
    '<field name="DATA" type="NX_NUMBER" nameType="any"/>'
    '<field name="FIELDNAME_errors" type="NX_NUMBER"/>'
    '</definition>' % NS,
    "NXcollection": '<definition %s name="NXcollection" type="group" '
    'extends="NXobject" ignoreExtraGroups="true" '
    'ignoreExtraFields="true"/>' % NS,
    "NXsample": '<definition %s name="NXsample" type="group" '
    'extends="NXobject"><field name="name"/>'
    '<field name="SAMPLE_temperature" nameType="partial"/>'
    '</definition>' % NS,
    "NXold": '<definition %s name="NXold" type="group" '
    'extends="NXobject" deprecated="use NXcollection"/>' % NS,
}

CONFIG = """<definition>
  <group type="NXentry" name="entry">
    <field name="title" type="NX_CHAR">scan</field>
    <field name="end_reason" type="NX_CHAR"/>
    <group type="NXinstrument" name="instrument">
      <group type="NXdetector" name="pilatus">
        <field name="distance" type="NX_CHAR"/>
        <field name="x_pixel_sise" type="NX_FLOAT"/>
        <field name="depends_on" type="NX_CHAR">.</field>
        <field name="old_field" type="NX_FLOAT"/>
        <field name="type" type="NX_CHAR">CMOS</field>
        <field name="$(name)" type="NX_FLOAT"/>
      </group>
      <group type="NXelectron_detector" name="edet"/>
      <group type="NXslit" name="slit"/>
      <group type="NXmonitor" name="monitor"/>
      <group type="NXdetecter" name="typo"/>
      <group type="$(type)" name="free"/>
    </group>
    <group type="NXdata" name="data">
      <field name="counts" type="NX_INT32"/>
    </group>
    <group type="NXcollection" name="extra">
      <field name="anything" type="NX_FLOAT"/>
      <group type="NXslit" name="s1"/>
    </group>
    <group type="NXsample" name="sample">
      <field name="cell_temperature" type="NX_FLOAT"/>
    </group>
    <group type="NXold" name="old"/>
    <group type="NXslit" name="s2"/>
  </group>
</definition>
"""


class NXSNXDLTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.nxdl = os.path.join(self.tmp, "definitions")
        os.makedirs(os.path.join(self.nxdl, "base_classes"))
        for name, xml in CLASSES.items():
            with open(os.path.join(self.nxdl, "base_classes",
                                   "%s.nxdl.xml" % name), "w") as fl:
                fl.write(xml)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def warnings(self, xml=CONFIG):
        defs = nxsnxdl.load(self.nxdl)
        return nxsnxdl.check(etree.fromstring(xml.encode()), defs)

    def texts(self, xml=CONFIG):
        return [text for _, text in self.warnings(xml)]

    def test_definitions(self):
        defs = nxsnxdl.Definitions(self.nxdl)
        self.assertEqual(len(defs.classes), len(CLASSES))
        self.assertIn("NXdetector", defs)
        # the base_classes directory can be given directly
        defs2 = nxsnxdl.Definitions(os.path.join(self.nxdl, "base_classes"))
        self.assertEqual(sorted(defs2.classes), sorted(defs.classes))
        # inherited fields
        detector = defs.resolve("NXdetector")
        self.assertIsNotNone(defs.find_field(detector, "depends_on"))
        self.assertIsNone(defs.resolve("NXunknown"))
        self.assertRaises(ValueError, nxsnxdl.Definitions, self.tmp)

    def test_names(self):
        self.assertTrue(nxsnxdl.Item("DATA", "any").matches("counts"))
        partial = nxsnxdl.Item("FIELDNAME_errors", "partial")
        self.assertTrue(partial.matches("counts_errors"))
        self.assertFalse(partial.matches("counts"))
        # capital letters can be substituted by an empty string
        identifier = nxsnxdl.Item("identifierNAME", "partial")
        self.assertTrue(identifier.matches("identifier"))
        self.assertTrue(identifier.matches("identifier_doi"))
        self.assertFalse(identifier.matches("identity"))
        # upper-case names of older definitions without nameType
        self.assertTrue(nxsnxdl.Item("FIELDNAME_errors").matches("x_errors"))
        self.assertEqual(nxsnxdl.Item("distance").nametype, "specified")
        self.assertFalse(nxsnxdl.Item("distance").matches("distances"))

    def test_type_families(self):
        self.assertEqual(nxsnxdl.type_family("NX_FLOAT64"), "float")
        self.assertEqual(nxsnxdl.type_family("ui32"), "int")
        self.assertEqual(nxsnxdl.type_family("string"), "char")
        self.assertIsNone(nxsnxdl.type_family("unknown"))

    def test_check(self):
        texts = self.texts()
        expected = [
            "field 'end_reason' is not defined in NXentry",
            "type NX_CHAR of field 'distance' does not fit NX_FLOAT",
            "field 'x_pixel_sise' is not defined in NXdetector",
            "deprecated field 'old_field' in NXdetector: use distance",
            "value 'CMOS' of field 'type' is not one of CCD, pixel",
            "group 'monitor' of type NXmonitor is not defined in "
            "NXinstrument",
            "group 's2' of type NXslit is not defined in NXentry",
            "unknown NeXus base class 'NXdetecter' of group 'typo'",
            "deprecated base class NXold: use NXcollection",
        ]
        for text in expected:
            self.assertTrue(any(text in msg for msg in texts),
                            "%s not in %s" % (text, texts))
        unexpected = ["'title'", "'depends_on'", "'edet'", "$(",
                      "'counts'", "'anything'", "'slit'", "'s1'",
                      "'cell_temperature'", "'free'"]
        for text in unexpected:
            self.assertFalse(any(text in msg for msg in texts),
                             "%s in %s" % (text, texts))
        self.assertEqual(len(texts), len(expected))

    def test_lines(self):
        lines = dict((text.split("'")[1], line)
                     for line, text in self.warnings()
                     if "'" in text)
        self.assertEqual(lines["end_reason"], 4)
        self.assertEqual(lines["x_pixel_sise"], 8)

    def test_validate(self):
        defs = nxsnxdl.load(self.nxdl)
        messages = validate(CONFIG, nxdl=defs)
        self.assertTrue(all(msg.level == "warning" for msg in messages))
        self.assertTrue(any("x_pixel_sise" in msg.text for msg in messages))
        self.assertTrue(is_valid(CONFIG, nxdl=defs))
        self.assertFalse(any("x_pixel_sise" in msg.text
                             for msg in validate(CONFIG)))

    def test_load_cache(self):
        # a release in the cache is used without downloading
        cache = os.path.join(self.tmp, "cache")
        target = os.path.join(cache, "v1.0", "base_classes")
        shutil.copytree(os.path.join(self.nxdl, "base_classes"), target)
        defs = nxsnxdl.load(version="v1.0", cache=cache)
        self.assertEqual(defs.path, target)
        self.assertEqual(len(defs.classes), len(CLASSES))

    def test_cache_dir(self):
        old = os.environ.get("XDG_CACHE_HOME")
        try:
            os.environ["XDG_CACHE_HOME"] = self.tmp
            self.assertEqual(nxsnxdl.cache_dir(),
                             os.path.join(self.tmp, "nxstools", "nxdl"))
        finally:
            if old is None:
                del os.environ["XDG_CACHE_HOME"]
            else:
                os.environ["XDG_CACHE_HOME"] = old

    def test_extract_archive(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for name, data in [
                    ("definitions-1.0/base_classes/NXentry.nxdl.xml",
                     CLASSES["NXentry"]),
                    ("definitions-1.0/applications/NXmx.nxdl.xml", "<x/>"),
                    ("definitions-1.0/base_classes/README.md", "readme")]:
                raw = data.encode()
                info = tarfile.TarInfo(name)
                info.size = len(raw)
                tar.addfile(info, io.BytesIO(raw))
        buf.seek(0)
        target = os.path.join(self.tmp, "extracted")
        os.makedirs(target)
        self.assertEqual(nxsnxdl.extract_base_classes(buf, target), 1)
        self.assertEqual(os.listdir(target), ["NXentry.nxdl.xml"])

    def test_command_line(self):
        fd, name = tempfile.mkstemp(suffix=".xml", dir=self.tmp)
        os.write(fd, CONFIG.encode())
        os.close(fd)
        cmd = [sys.executable, "-m", "nxstools.nxsvalidator"]
        res = subprocess.run(cmd + ["--nxdl", self.nxdl, name],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 0)
        self.assertIn("x_pixel_sise", res.stdout)
        res = subprocess.run(cmd + ["--nxdl", self.tmp, name],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 2)
        self.assertIn("NeXus definitions", res.stderr)

    @unittest.skipUnless(os.environ.get("NXSTOOLS_TEST_NETWORK"),
                         "set NXSTOOLS_TEST_NETWORK to test downloads")
    def test_download(self):
        defs = nxsnxdl.load(cache=os.path.join(self.tmp, "cache"))
        self.assertIn("NXentry", defs)
        self.assertTrue(len(defs.classes) > 100)


if __name__ == '__main__':
    unittest.main()
