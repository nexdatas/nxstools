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
#
""" nxscreate onlineds --client-source: the direct tango attribute with
the Sardana pool element as its client source, with mocked tango devices
"""

import os
import unittest
import xml.etree.ElementTree as et
from unittest.mock import MagicMock, patch

from nxstools import nxscreator
from nxstools.nxscreator import Device, Creator

HOST = "haspp08mono:10000"


def proxies(devices):
    """ a DeviceProxy replacement for alias -> (device name, attributes,
    TangoAttribute value) of the pool elements

    :param devices: pool elements: host/alias ->
                    (name, attributes, tango attribute)
    :type devices: :obj:`dict`
    """
    def proxy(name):
        if name not in devices:
            raise Exception("no device %s" % name)
        dname, attrs, tattr = devices[name]
        dp = MagicMock()
        dp.name.return_value = dname
        dp.get_attribute_list.return_value = attrs
        dp.read_attribute.return_value.value = tattr
        return dp
    return proxy


class NXSCreateClientSourceTest(unittest.TestCase):

    def device(self, name, module, tdevice, sardananame=None, dtype=None):
        dv = Device()
        dv.name = name
        dv.module = module
        dv.dtype = dtype or "counter"
        dv.tdevice = tdevice
        dv.hostname = HOST
        dv.sardananame = sardananame
        dv.splitHostPort()
        return dv

    POOL = {
        HOST + "/sl1h": ("motor/omsvme58_exp/4", ["Position"], None),
        HOST + "/temp_ap": ("expchan/tangoattributectctrl/35",
                            ["Value", "TangoAttribute"],
                            "haspp08mono:10000/p08/pilcscanslave/exp.06/adc3"),
        HOST + "/exp_c04": ("expchan/sis3820_exp/4", ["Value"], None),
    }

    @patch.object(nxscreator, "PYTANGO", True)
    @patch.object(nxscreator.tango, "DeviceProxy")
    def test_motor(self, dproxy):
        dproxy.side_effect = proxies(self.POOL)
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor")
        dv.findAttribute(HOST, True, True)
        self.assertEqual(dv.attribute, "Position")
        self.assertEqual(dv.tdevice, "p08/motor/exp.04")
        self.assertEqual(dv.group, "__CLIENT__")
        self.assertEqual(
            dv.clientsource, HOST + "/motor/omsvme58_exp/4/position")
        # without the option as before
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor")
        dv.findAttribute(HOST, True)
        self.assertIsNone(dv.clientsource)
        self.assertEqual(dv.tdevice, "p08/motor/exp.04")

    @patch.object(nxscreator, "PYTANGO", True)
    @patch.object(nxscreator.tango, "DeviceProxy")
    def test_tangoattribute_channel(self, dproxy):
        dproxy.side_effect = proxies(self.POOL)
        dv = self.device("ap_temperature", "tangoattributectctrl",
                         "p08/eurotherm2604/01", "temp_ap")
        dv.findAttribute(HOST, False, True)
        # the attribute which the pool channel reads, not the online.xml one
        self.assertEqual(dv.tdevice, "p08/pilcscanslave/exp.06")
        self.assertEqual(dv.attribute, "adc3")
        self.assertIsNone(dv.sdevice)
        self.assertEqual((dv.host, dv.port), ("haspp08mono", "10000"))
        self.assertEqual(dv.group, "__CLIENT__")
        self.assertEqual(
            dv.clientsource,
            HOST + "/expchan/tangoattributectctrl/35/value")
        # without the option: the pool channel as before
        dv = self.device("ap_temperature", "tangoattributectctrl",
                         "p08/eurotherm2604/01", "temp_ap")
        dv.findAttribute(HOST, False)
        self.assertEqual(dv.sdevice, "expchan/tangoattributectctrl/35")
        self.assertEqual(dv.attribute, "Value")
        self.assertIsNone(dv.clientsource)

    @patch.object(nxscreator, "PYTANGO", True)
    @patch.object(nxscreator.tango, "DeviceProxy")
    def test_counter(self, dproxy):
        dproxy.side_effect = proxies(self.POOL)
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04")
        dv.findAttribute(HOST, False, True)
        self.assertEqual(dv.tdevice, "p08/counter/exp.04")
        self.assertEqual(dv.attribute, "Counts")
        self.assertIsNone(dv.sdevice)
        self.assertEqual(
            dv.clientsource, HOST + "/expchan/sis3820_exp/4/value")

    @patch.object(nxscreator, "PYTANGO", True)
    @patch.object(nxscreator.tango, "DeviceProxy")
    def test_no_pool_element(self, dproxy):
        dproxy.side_effect = proxies({})
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04")
        dv.findAttribute(HOST, False, True)
        # the fallback attribute of the device, as before
        self.assertEqual(dv.attribute, "Counts")
        self.assertIsNone(dv.clientsource)
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor")
        dv.findAttribute(HOST, False, True)
        self.assertIsNone(dv.clientsource)

    def test_datasource_xml(self):
        xml = Creator._createTangoDataSource(
            "temp_ap", None, None, None, "p08/pilcscanslave/exp.06",
            "adc3", "haspp08mono", "10000", "__CLIENT__",
            clientsource=HOST + "/expchan/tangoattributectctrl/35/value")
        ds = et.fromstring(xml).find("datasource")
        self.assertEqual(ds.get("name"), "temp_ap")
        self.assertEqual(ds.find("device").get("name"),
                         "p08/pilcscanslave/exp.06")
        self.assertEqual(ds.find("record").get("name"), "adc3")
        self.assertEqual(
            [cl.get("source") for cl in ds.findall("client")],
            [HOST + "/expchan/tangoattributectctrl/35/value"])
        # valid for the nxsconfig schema
        from lxml import etree
        rng = etree.RelaxNG(etree.parse(os.path.join(
            os.path.dirname(os.path.abspath(nxscreator.__file__)),
            "schemas", "nxsconfig.rng")))
        self.assertTrue(rng.validate(etree.fromstring(xml.encode())),
                        rng.error_log)
        # without a client source no client tag
        xml = Creator._createTangoDataSource(
            "sl1h", None, None, None, "p08/motor/exp.04", "Position",
            "haspp08mono", "10000", "__CLIENT__")
        self.assertEqual(et.fromstring(xml).findall(".//client"), [])


if __name__ == '__main__':
    unittest.main()
