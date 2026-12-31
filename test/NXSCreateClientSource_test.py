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

import argparse
import os
import tempfile
import unittest
import xml.etree.ElementTree as et
from unittest.mock import MagicMock, patch

from nxstools import nxscreator
from nxstools.nxscreator import Device, Creator, OnlineDSCreator

#: (:obj:`str`) tango host of the pool
HOST = "haspp08mono:10000"

#: (:obj:`dict`) pool elements: host/alias ->
#:    (device name, Sardana class, attributes, TangoAttribute value)
POOL = {
    HOST + "/sl1h": ("motor/omsvme58_exp/4", "Motor", ["Position"], None),
    HOST + "/psl": ("pm/slit/1", "PseudoMotor", ["Position"], None),
    HOST + "/temp_ap": ("expchan/tangoattributectctrl/35", "CTExpChannel",
                        ["Value", "TangoAttribute"],
                        "p08/pilcscanslave/exp.06/adc3"),
    HOST + "/exp_c04": ("expchan/sis3820_exp/4", "CTExpChannel", ["Value"],
                        None),
    HOST + "/eurotherm": ("p08/eurotherm2604/01", "Eurotherm2604",
                          ["Temperature"], None),
}


def proxies(devices):
    """ a DeviceProxy replacement for the devices

    :param devices: devices: host/alias -> (name, class, attributes,
                    tango attribute)
    :type devices: :obj:`dict`
    """
    def proxy(name):
        if name not in devices:
            raise Exception("no device %s" % name)
        dname, dclass, attrs, tattr = devices[name]
        dp = MagicMock()
        dp.name.return_value = dname
        dp.info.return_value.dev_class = dclass
        dp.get_attribute_list.return_value = attrs
        dp.read_attribute.return_value.value = tattr
        return dp
    return proxy


def withTangoAttribute(value):
    """ the pool with another TangoAttribute of temp_ap """
    pool = dict(POOL)
    pool[HOST + "/temp_ap"] = POOL[HOST + "/temp_ap"][:3] + (value,)
    return pool


@unittest.skipIf(not nxscreator.PYTANGO, "PyTango not available")
class NXSCreateClientSourceTest(unittest.TestCase):

    def setUp(self):
        self.dproxy = patch.object(
            nxscreator.tango, "DeviceProxy", create=True,
            side_effect=proxies(POOL)).start()
        self.addCleanup(patch.stopall)
        patch.object(nxscreator, "PYTANGO", True).start()

    def device(self, name, module, tdevice, sardananame=None, dtype=None,
               hostname="haspp08:10000"):
        dv = Device()
        dv.name = name
        dv.module = module
        dv.dtype = dtype or "counter"
        dv.tdevice = tdevice
        dv.hostname = hostname
        dv.sardananame = sardananame
        dv.splitHostPort()
        return dv

    def temp_ap(self):
        return self.device("ap_temperature", "tangoattributectctrl",
                           "p08/eurotherm2604/01", "temp_ap")

    def test_motor(self):
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor")
        dv.findAttribute(HOST, True, True)
        self.assertEqual(dv.attribute, "Position")
        self.assertEqual(dv.tdevice, "p08/motor/exp.04")
        self.assertEqual(dv.group, "__CLIENT__")
        self.assertIsNone(dv.direct)
        self.assertEqual(
            dv.clientsource, HOST + "/motor/omsvme58_exp/4/position")
        # without the option as before
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor")
        dv.findAttribute(HOST, True)
        self.assertIsNone(dv.clientsource)

    def test_pseudo_motor_alias(self):
        # a pseudo motor with the alias is not the pool motor of the device
        dv = self.device("psl", "oms58", "p08/motor/exp.05", "psl",
                         "stepping_motor")
        dv.findAttribute(HOST, False, True)
        self.assertIsNone(dv.clientsource)
        self.assertEqual(dv.clientmessage, "no pool motor")

    def test_tangoattribute_channel(self):
        dv = self.temp_ap()
        dv.findAttribute(HOST, False, True)
        # the attribute which the pool channel reads, on the pool host
        self.assertEqual(dv.direct, ("haspp08mono", "10000",
                                     "p08/pilcscanslave/exp.06", "adc3"))
        self.assertEqual(
            dv.clientsource,
            HOST + "/expchan/tangoattributectctrl/35/value")
        # the fields of the device as without the option
        self.assertEqual(dv.tdevice, "p08/eurotherm2604/01")
        self.assertEqual(dv.sdevice, "expchan/tangoattributectctrl/35")
        self.assertEqual(dv.attribute, "Value")
        # without the option
        dv = self.temp_ap()
        dv.findAttribute(HOST, False)
        self.assertIsNone(dv.clientsource)
        self.assertIsNone(dv.direct)
        self.assertEqual(dv.sdevice, "expchan/tangoattributectctrl/35")

    def test_tangoattribute_forms(self):
        for value, direct in (
                ("tango://haspp08b:10001/p08/a/b/c",
                 ("haspp08b", "10001", "p08/a/b", "c")),
                # a host without a port
                ("haspp08b/p08/a/b/c", ("haspp08b", "10000", "p08/a/b", "c")),
                # an alias
                ("eurotherm/temperature",
                 ("haspp08mono", "10000", "p08/eurotherm2604/01",
                  "temperature"))):
            with self.subTest(value=value):
                self.dproxy.side_effect = proxies(withTangoAttribute(value))
                dv = self.temp_ap()
                dv.findAttribute(HOST, False, True)
                self.assertEqual(dv.direct, direct)
        for value in ("p08/a/b/c#dbase=no", "unknown/temperature", "a//b/c",
                      "x"):
            with self.subTest(value=value):
                self.dproxy.side_effect = proxies(withTangoAttribute(value))
                dv = self.temp_ap()
                dv.findAttribute(HOST, False, True)
                self.assertIsNone(dv.direct)
                self.assertIsNone(dv.clientsource)
                self.assertTrue(dv.clientmessage)

    def test_counter(self):
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04")
        dv.findAttribute(HOST, False, True)
        self.assertEqual(dv.direct, ("haspp08", "10000",
                                     "p08/counter/exp.04", "Counts"))
        self.assertEqual(
            dv.clientsource, HOST + "/expchan/sis3820_exp/4/value")
        self.assertEqual(dv.sdevice, "expchan/sis3820_exp/4")

    def test_no_pool_element(self):
        self.dproxy.side_effect = proxies({})
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04")
        dv.findAttribute(HOST, False, True)
        # the fallback attribute of the device, as before
        self.assertEqual(dv.attribute, "Counts")
        self.assertIsNone(dv.clientsource)
        self.assertIsNone(dv.direct)
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor")
        dv.findAttribute(HOST, False, True)
        self.assertIsNone(dv.clientsource)

    def onlineds(self, clientsource):
        xml = ('<?xml version="1.0"?><hw><device>'
               '<name>ap_Temperature</name>'
               '<sardananame>temp_ap</sardananame>'
               '<type>counter</type><module>tangoattributectctrl</module>'
               '<device>p08/eurotherm2604/01</device>'
               '<control>tango</control>'
               '<hostname>haspp08:10000</hostname></device></hw>')
        with tempfile.NamedTemporaryFile(
                "w", suffix=".xml", delete=False) as fl:
            fl.write(xml)
        self.addCleanup(os.unlink, fl.name)
        options = argparse.Namespace(
            xmlpackage=None, lower=True, clientlike=False,
            clientsource=clientsource, external=None, server=None,
            directory=None, file="", verbose=False, database=False,
            overwrite=True)
        with patch.object(nxscreator, "getServerTangoHost",
                          return_value=HOST), \
                patch.object(nxscreator, "findClassName",
                             return_value="eurotherm2604") as fcn:
            creator = OnlineDSCreator(options, [fl.name], printouts=False)
            creator.createXMLs()
        return creator.datasources, fcn

    def test_onlineds(self):
        datasources, fcn = self.onlineds(True)
        ds = et.fromstring(datasources["temp_ap"]).find("datasource")
        device = ds.find("device")
        self.assertEqual(device.get("name"), "p08/pilcscanslave/exp.06")
        self.assertEqual(device.get("hostname"), "haspp08mono")
        self.assertEqual(device.get("port"), "10000")
        # read directly: no __CLIENT__ group
        self.assertIsNone(device.get("group"))
        self.assertEqual(ds.find("record").get("name"), "adc3")
        self.assertEqual(
            [cl.get("source") for cl in ds.findall("client")],
            [HOST + "/expchan/tangoattributectctrl/35/value"])
        # the module class of the online.xml device, not of TangoAttribute
        for call in fcn.call_args_list:
            self.assertEqual(call[0][1], "p08/eurotherm2604/01")
        # without the option the pool channel as before
        datasources, _ = self.onlineds(False)
        ds = et.fromstring(datasources["temp_ap"]).find("datasource")
        self.assertEqual(ds.find("device").get("name"),
                         "expchan/tangoattributectctrl/35")
        self.assertEqual(ds.find("device").get("group"), "__CLIENT__")
        self.assertEqual(ds.findall("client"), [])


class NXSCreateClientSourceXMLTest(unittest.TestCase):

    def test_datasource_xml(self):
        xml = Creator._createTangoDataSource(
            "temp_ap", None, None, None, "p08/pilcscanslave/exp.06",
            "adc3", "haspp08mono", "10000", None,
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
