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
# \file NXSValidator_test.py
# unittests for the validator of XML configurations
#
import glob
import os
import subprocess
import sys
import tempfile
import unittest

from nxstools import nxsvalidator
from nxstools.nxsvalidator import validate, is_valid

TEMPLATES = os.path.join(
    os.path.dirname(os.path.abspath(nxsvalidator.__file__)), "xmltemplates")

VALID = """<?xml version="1.0"?>
<definition>
  <group type="NXentry" name="$var.entryname#'scan'$var.serialno">
    <field name="title" type="NX_CHAR">
      <strategy mode="INIT"/>$datasources.title</field>
    <group type="NXinstrument">
      <group type="NXdetector" name="pilatus">
        <field name="data" type="NX_UINT32" units="counts" signal="1">
          <dimensions rank="2">
            <dim index="1" value="195"/>
            <dim index="2" value="$datasources.width"/>
          </dimensions>
          <chunk rank="2">
            <dim index="1" value="195"/>
            <dim index="2" value="487"/>
          </chunk>
          <strategy mode="STEP" grows="1" compression="true" rate="4"
                    canfail="true">
            <filter index="0" name="shuffle"/>
            <filter index="1" id="32008" cd_values="0,2"
                    availability="optional"/>
          </strategy>
          <datasource type="TANGO" name="pilatus">
            <device name="p09/pilatus/1" member="attribute"
                    hostname="haso" port="10000"/>
            <record name="LastImage"/>
          </datasource>
        </field>
        <field name="distance" type="float64" units="mm">2.5</field>
        <vds name="frames" type="NX_UINT32">
          <dimensions rank="1"><dim index="1" value="4"/></dimensions>
          <map target="raw.h5://entry/data">
            <dimensions rank="1"><dim index="1" value="4"/></dimensions>
            <sourceview>
              <selection rank="1">
                <slice index="1" start="0" stop="8" step="2"/>
              </selection>
            </sourceview>
          </map>
        </vds>
      </group>
    </group>
    <group type="NXdata" name="data">
      <link name="data" target="/NXentry/NXinstrument/pilatus/data"/>
      <link name="mask">
        <strategy mode="FINAL"/>
        <datasource type="CLIENT" name="mask_link">
          <record name="mask_link"/>
        </datasource>
      </link>
      <field name="energy" type="NX_FLOAT64">
        <strategy mode="STEP"/>
        <datasource type="PYEVAL" name="energy">
          <datasource type="CLIENT" name="wavelength">
            <record name="wavelength"/>
          </datasource>
          <result name="energy">ds.energy = 12.398 / ds.wavelength</result>
        </datasource>
      </field>
      <field name="pressure" type="NX_FLOAT">
        <strategy mode="FINAL"/>
        <datasource type="DB" name="pressure">
          <database dbtype="MYSQL" dbname="tango" hostname="haso"/>
          <query format="SCALAR">SELECT pressure FROM sensors</query>
        </datasource>
      </field>
      <field name="temperature" type="NX_FLOAT">
        <strategy mode="STEP"/>
        <datasource type="MYSOURCE" name="temperature">
          <mytag channel="3"><nested/></mytag>
        </datasource>
      </field>
    </group>
  </group>
</definition>
"""


def errors(messages):
    return [msg.text for msg in messages if msg.level == "error"]


def warnings(messages):
    return [msg.text for msg in messages if msg.level == "warning"]


def component(content):
    return '<definition><group type="NXentry" name="entry">' + \
        content + '</group></definition>'


class NXSValidatorTest(unittest.TestCase):

    def test_templates(self):
        templates = sorted(glob.glob(os.path.join(TEMPLATES, "*.xml")))
        self.assertTrue(len(templates) > 100)
        for dialect in nxsvalidator.DIALECTS:
            for name in templates:
                with open(name, "rb") as fl:
                    messages = validate(fl.read(), dialect)
                self.assertEqual(errors(messages), [],
                                 "%s (%s)" % (name, dialect))

    def test_valid(self):
        messages = validate(VALID)
        self.assertEqual(errors(messages), [])
        self.assertEqual(warnings(messages), [])
        self.assertTrue(is_valid(VALID))
        self.assertTrue(is_valid(VALID.encode()))

    def test_datasource_component(self):
        xml = '<definition><datasource type="CLIENT" name="title">' \
            '<record name="title"/></datasource></definition>'
        self.assertTrue(is_valid(xml))
        self.assertTrue(is_valid(
            '<datasource type="CLIENT"><record name="x"/></datasource>'))

    def test_syntax_error(self):
        messages = validate("<definition><group type='NXentry'>")
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].level, "error")
        self.assertTrue(messages[0].line)

    def test_unknown_dialect(self):
        self.assertRaises(ValueError, validate, VALID, "unknown")

    def test_structure(self):
        cases = {
            "unknown element": '<field name="x"><unknown/></field>',
            "group without type": '<group name="x"/>',
            "field without name": '<field type="NX_CHAR"/>',
            "datasource in group":
            '<group type="NXdata"><datasource type="CLIENT">'
            '<record name="x"/></datasource></group>',
            "wrong mode": '<field name="x"><strategy mode="ALWAYS"/>'
            '<datasource type="CLIENT"><record name="x"/></datasource>'
            '</field>',
            "wrong member": '<field name="x"><datasource type="TANGO">'
            '<device name="a/b/c" member="pipe"/><record name="y"/>'
            '</datasource></field>',
            "wrong dbtype": '<field name="x"><datasource type="DB">'
            '<database dbtype="SQLITE"/><query>SELECT 1</query>'
            '</datasource></field>',
            "wrong rank": '<field name="x"><dimensions rank="two"/></field>',
            "wrong availability": '<field name="x"><strategy>'
            '<filter id="1" availability="maybe"/></strategy></field>',
            "record without name": '<field name="x"><datasource '
            'type="CLIENT"><record/></datasource></field>',
        }
        for case, content in cases.items():
            self.assertNotEqual(errors(validate(component(content))), [],
                                case)

    def test_placeholders(self):
        xml = component(
            '<field name="x" type="$(type)">'
            '<dimensions rank="$var.rank">'
            '<dim index="1" value="$datasources.n"/></dimensions>'
            '<strategy mode="$(mode)" canfail="$var.canfail"/>'
            '$datasources.x</field>')
        self.assertEqual(errors(validate(xml)), [])
        strict = errors(validate(xml, strict=True))
        self.assertTrue(strict)
        self.assertTrue(all("not substituted" in msg for msg in strict))

    def test_types(self):
        xml = component('<field name="x" type="complex64"/>')
        self.assertTrue(any("unknown type 'complex64'" in msg
                            for msg in errors(validate(xml))))
        self.assertEqual(errors(validate(xml, "pninexus")), [])
        xml = component('<field name="x" type="NX_FLOAT33"/>')
        self.assertTrue(errors(validate(xml)))
        self.assertTrue(errors(validate(xml, "pninexus")))

    def test_datasources(self):
        cases = {
            "CLIENT without record": '<datasource type="CLIENT"/>',
            "TANGO without device":
            '<datasource type="TANGO"><record name="x"/></datasource>',
            "DB without query":
            '<datasource type="DB"><database dbtype="MYSQL"/></datasource>',
            "PYEVAL without result": '<datasource type="PYEVAL"/>',
            "nested in CLIENT":
            '<datasource type="CLIENT"><record name="x"/>'
            '<datasource type="CLIENT" name="y"><record name="y"/>'
            '</datasource></datasource>',
            "nested without name":
            '<datasource type="PYEVAL"><datasource type="CLIENT">'
            '<record name="y"/></datasource>'
            '<result>ds.result = 1</result></datasource>',
        }
        for case, content in cases.items():
            xml = component('<field name="x">%s</field>' % content)
            self.assertNotEqual(errors(validate(xml)), [], case)

    def test_dimensions(self):
        xml = component(
            '<field name="x"><dimensions rank="2">'
            '<dim index="1" value="2"/></dimensions></field>')
        self.assertTrue(any("rank 2 with 1" in msg
                            for msg in errors(validate(xml))))
        xml = component(
            '<field name="x"><dimensions rank="2">'
            '<dim index="1" value="2"/><dim index="1" value="3"/>'
            '</dimensions></field>')
        self.assertTrue(any("repeated indices" in msg
                            for msg in errors(validate(xml))))

    def test_warnings(self):
        xml = component('<field name="x"><strategy mode="STEP"/>1</field>')
        messages = validate(xml)
        self.assertEqual(errors(messages), [])
        self.assertTrue(any("without a datasource" in msg
                            for msg in warnings(messages)))

    def test_pninexus(self):
        messages = validate(VALID, "pninexus")
        self.assertEqual(errors(messages), [])
        self.assertTrue(any("link 'mask'" in msg
                            for msg in warnings(messages)))
        xml = component(
            '<vds name="v" type="NX_FLOAT32"><dimensions rank="2"/>'
            '<map>$datasources.vmap<strategy mode="STEP"/></map></vds>')
        self.assertTrue(any("vds 'v'" in msg
                            for msg in warnings(validate(xml, "pninexus"))))
        self.assertEqual(warnings(validate(xml)), [])

    def test_command_line(self):
        fd, valid = tempfile.mkstemp(suffix=".xml")
        os.write(fd, VALID.encode())
        os.close(fd)
        fd, invalid = tempfile.mkstemp(suffix=".xml")
        os.write(fd, component('<field name="x"><unknown/></field>')
                 .encode())
        os.close(fd)
        try:
            cmd = [sys.executable, "-m", "nxstools.nxsvalidator"]
            res = subprocess.run(cmd + [valid], capture_output=True,
                                 text=True)
            self.assertEqual(res.returncode, 0)
            self.assertIn("valid", res.stdout)
            res = subprocess.run(cmd + [valid, invalid],
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 1)
            self.assertIn("%s: error: line 1" % invalid, res.stdout)
            res = subprocess.run(cmd + ["--strict", "-q", "-"],
                                 input=VALID, capture_output=True,
                                 text=True)
            self.assertEqual(res.returncode, 1)
            self.assertIn("<stdin>: error", res.stdout)
            self.assertNotIn("valid", res.stdout)
        finally:
            os.remove(valid)
            os.remove(invalid)


if __name__ == '__main__':
    unittest.main()
