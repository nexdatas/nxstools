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
import contextlib
import io
import os
import tempfile
import unittest
import xml.etree.ElementTree as et
from unittest.mock import MagicMock, patch

from nxstools import nxscreator
from nxstools.nxsargparser import NXSArgParser
from nxstools.nxscreate import OnlineDS
from nxstools.nxscreator import Device, Creator, OnlineDSCreator

#: (:obj:`str`) tango host of the pool
HOST = "haspp08mono:10000"

#: (:obj:`dict`) pool elements: host/alias ->
#:    (device name, Sardana class, attributes, TangoAttribute value)
POOL = {
    HOST + "/sl1h": ("motor/omsvme58_exp/4", "Motor", ["Position"], None),
    HOST + "/psl": ("pm/slit/1", "PseudoMotor", ["Position"], None),
    HOST + "/temp_ap": ("expchan/tangoattributectctrl/35", "CTExpChannel",
                        ["Value", "TangoAttribute", "Formula"],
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
    def hardware(name):
        """ a tango device of online.xml """
        if name in HARDWARE and HARDWARE[name] is None:
            raise Exception("%s is not exported" % name)
        attrs = {"Position": "SCALAR", "Counts": "SCALAR",
                 "Value": "SCALAR", "adc3": "SCALAR", "Data": "SPECTRUM",
                 "temperature": "SCALAR", "c": "SCALAR"}
        attrs.update(HARDWARE.get(name, {}))
        attrs = {at: fm for at, fm in attrs.items() if fm}
        dp = MagicMock()
        dp.get_attribute_list.return_value = list(attrs)

        def config(attr):
            res = MagicMock()
            res.data_format = "tango._tango.AttrDataFormat.%s" % attrs[
                {at.lower(): at for at in attrs}[attr.lower()]]
            return res
        dp.get_attribute_config.side_effect = config
        return dp

    def proxy(name):
        if name not in devices:
            if name.count("/") == 3:
                return hardware(name)
            raise Exception("no device %s" % name)
        dname, dclass, attrs, tattr = devices[name]
        dp = MagicMock()
        dp.name.return_value = dname
        dp.info.return_value.dev_class = dclass
        dp.get_attribute_list.return_value = attrs
        values = dict(ATTRIBUTES)
        values["TangoAttribute"] = tattr
        values.update(EXTRA.get(name, {}))
        dp.get_attribute_list.return_value = list(attrs) + [
            at for at in EXTRA.get(name, {}) if at not in attrs]

        def read(attr):
            res = MagicMock()
            res.value = values[attr]
            return res
        dp.read_attribute.side_effect = read
        return dp
    return proxy


#: (:obj:`dict`) default attribute values of the pool elements
ATTRIBUTES = {"Offset": 0.0, "Sign": 1, "Formula": "VALUE"}

#: (:obj:`dict`) further attribute values: host/alias -> {attr: value}
EXTRA = {}


#: (:obj:`dict`) tango devices: host:port/device -> {attribute: format},
#:    None without the attribute or the device
HARDWARE = {}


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
        self.addCleanup(EXTRA.clear)
        self.addCleanup(HARDWARE.clear)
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
        # read directly, also with clientlike
        self.assertIsNone(dv.group)
        self.assertIsNone(dv.direct)
        self.assertEqual(
            dv.clientsource, HOST + "/motor/omsvme58_exp/4/position")
        # without the option as before
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor")
        dv.findAttribute(HOST, True)
        self.assertIsNone(dv.clientsource)
        self.assertEqual(dv.group, "__CLIENT__")

    def test_motor_other_attribute(self):
        # another attribute than the Position of the pool motor: no client
        # source, as before
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04/EncoderPosition",
                         "sl1h", "stepping_motor")
        dv.findAttribute(HOST, True, True)
        self.assertEqual(dv.attribute, "EncoderPosition")
        self.assertIsNone(dv.clientsource)
        self.assertEqual(dv.group, "__CLIENT__")
        self.assertEqual(dv.clientmessage,
                         "the attribute EncoderPosition is not the Position")

    def test_motor_offset_or_sign(self):
        # a user position of the pool motor different from the dial one
        for extra in ({"Offset": 2.5}, {"Sign": -1}):
            with self.subTest(extra=extra):
                self.addCleanup(EXTRA.clear)
                EXTRA[HOST + "/sl1h"] = extra
                dv = self.device("sl1h", "oms58", "p08/motor/exp.04",
                                 "sl1h", "stepping_motor")
                dv.findAttribute(HOST, True, True)
                self.assertIsNone(dv.clientsource)
                self.assertEqual(dv.group, "__CLIENT__")
                self.assertEqual(dv.clientmessage,
                                 "the pool motor has an offset or a sign")

    def test_motor_name_after_sardana_name(self):
        # a stale sardana name: the name as the pool alias
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h_old",
                         "stepping_motor")
        dv.findAttribute(HOST, True, True)
        self.assertEqual(
            dv.clientsource, HOST + "/motor/omsvme58_exp/4/position")

    def test_motor_is_pool_motor(self):
        dv = self.device("sl1h", "oms58", "motor/omsvme58_exp/4", "sl1h",
                         "stepping_motor", hostname=HOST)
        dv.findAttribute(HOST, True, True)
        self.assertIsNone(dv.clientsource)
        self.assertEqual(dv.group, "__CLIENT__")
        self.assertEqual(dv.clientmessage, "the device is the pool motor")

    def test_counter_attribute_of_device_path(self):
        # another attribute than the one of the pool channel: no client
        # source
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04/Counts2",
                         "exp_c04")
        dv.findAttribute(HOST, False, True)
        self.assertIsNone(dv.direct)
        self.assertIsNone(dv.clientsource)
        self.assertEqual(dv.clientmessage,
                         "the attribute Counts2 is not the Counts of the "
                         "pool channel")
        # the attribute of the pool channel in the device path
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04/Counts",
                         "exp_c04")
        dv.findAttribute(HOST, False, True)
        self.assertEqual(dv.direct, ("haspp08", "10000",
                                     "p08/counter/exp.04", "Counts"))

    def test_counter_without_port(self):
        # the online.xml host without a port: the port 10000
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04", hostname="haspp08")
        dv.findAttribute(HOST, False, True)
        self.assertEqual(dv.direct, ("haspp08", "10000",
                                     "p08/counter/exp.04", "Counts"))

    def test_no_pool_channel_message(self):
        self.dproxy.side_effect = proxies({})
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04")
        dv.findAttribute(HOST, False, True)
        self.assertIsNone(dv.clientsource)
        self.assertIn("no pool channel: no device", dv.clientmessage)
        # without the option no message
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04")
        dv.findAttribute(HOST, False)
        self.assertIsNone(dv.clientmessage)

    def test_formula(self):
        # a formula of the pool channel other than VALUE: no client source
        self.addCleanup(EXTRA.clear)
        EXTRA[HOST + "/temp_ap"] = {"Formula": "VALUE/10"}
        dv = self.temp_ap()
        dv.findAttribute(HOST, False, True)
        self.assertIsNone(dv.clientsource)
        self.assertIsNone(dv.direct)
        self.assertEqual(dv.clientmessage,
                         "the Formula 'VALUE/10' is not VALUE")
        EXTRA[HOST + "/temp_ap"] = {"Formula": " value "}
        dv = self.temp_ap()
        dv.findAttribute(HOST, False, True)
        self.assertIsNotNone(dv.clientsource)

    def test_tangoattribute_of_other_host(self):
        # a device of the pool element name on another tango host
        self.dproxy.side_effect = proxies(withTangoAttribute(
            "otherhost:10000/expchan/tangoattributectctrl/35/value"))
        dv = self.temp_ap()
        dv.findAttribute(HOST, False, True)
        self.assertEqual(dv.direct, ("otherhost", "10000",
                                     "expchan/tangoattributectctrl/35",
                                     "value"))
        self.assertEqual(
            dv.clientsource,
            HOST + "/expchan/tangoattributectctrl/35/value")

    def test_client_source_name(self):
        # a pool host without a port: tango finds the pool element, i.e.
        # the keys of POOL, only with the port
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04")
        dv.sardanahostname = "haspp08mono"
        dv.findAttribute("otherhost:10000", False, True)
        self.assertEqual(
            dv.clientsource, "haspp08mono:10000/expchan/sis3820_exp/4/value")
        self.assertEqual(
            Device._clientSourceName("HASPP08mono", "Motor/Omsvme58_exp/4",
                                     "Position"),
            "haspp08mono:10000/motor/omsvme58_exp/4/position")

    def channel(self, module, direct, extra=None):
        """ the device of a pool channel of a module """
        self.addCleanup(EXTRA.clear)
        EXTRA[HOST + "/exp_c04"] = extra or {}
        dv = self.device("exp_c04", module, "p08/dev/exp.04", "exp_c04")
        dv.findAttribute(HOST, False, True)
        if direct is None:
            self.assertIsNone(dv.direct)
            self.assertIsNone(dv.clientsource)
            # as without the option
            self.assertEqual(dv.group, "__CLIENT__")
            self.assertEqual(dv.attribute, "Value")
            self.assertTrue(dv.clientmessage)
        else:
            self.assertEqual(
                dv.direct, ("haspp08", "10000", "p08/dev/exp.04", direct))
            self.assertIsNotNone(dv.clientsource)
            self.assertIsNone(dv.clientmessage)
        return dv

    def test_modules(self):
        # only modules whose pool channels read the same attribute
        for module, direct, extra in (
                ("sis3820", "Counts", None),
                ("v260", "Counts", None),
                ("sis3610", "Value", None),
                ("mca_8701", "Data", None),
                ("vfcadc", "Counts", {"FlagReadVoltage": 0}),
                ("vfcadc", None, {"FlagReadVoltage": 1}),
                # the axis attribute cannot be read
                ("vfcadc", None, None),
                ("tip850adc", "Value", {"Conversion": 1.0}),
                ("tip850adc", None, {"Conversion": 10.0}),
                ("dgg2", None, None),
                ("tip830", None, None),
                ("mca_sis3302", None, None),
                ("counter_tango", None, None)):
            with self.subTest(module=module, extra=extra):
                pool = dict(POOL)
                if module.startswith("mca"):
                    pool[HOST + "/exp_c04"] = (
                        "expchan/mca/4", "OneDExpChannel", ["Value"], None)
                self.dproxy.side_effect = proxies(pool)
                self.channel(module, direct, extra)

    def motor(self):
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor")
        dv.findAttribute(HOST, True, True)
        return dv

    def test_tango_device(self):
        # the pool element has to use the online.xml device
        for name, same in (
                ("haspp08:10000/p08/motor/exp.04", True),
                ("tango://haspp08.desy.de:10000/P08/motor/exp.04", True),
                ("p08/motor/exp.04", True),
                ("haspp08:10000/p08/motor/exp.05", False),
                ("haspp09:10000/p08/motor/exp.04", False)):
            with self.subTest(name=name):
                EXTRA[HOST + "/sl1h"] = {"TangoDevice": name}
                dv = self.motor()
                self.assertEqual(dv.clientsource is not None, same)
                self.assertEqual(dv.group, None if same else "__CLIENT__")
                if not same:
                    self.assertEqual(dv.clientmessage,
                                     "the pool element uses " + name)
        # a channel
        self.channel("sis3820", "Counts",
                     {"TangoDevice": "haspp08:10000/p08/dev/exp.04"})
        self.channel("sis3820", None,
                     {"TangoDevice": "haspp08:10000/p08/dev/exp.05"})

    def test_direct_attribute(self):
        # the attribute of the device: missing, of another format, not
        # available, or of a Standa motor
        name = "haspp08:10000/p08/motor/exp.04"
        for attrs, message in (
                ({"Position": None}, "has no attribute Position"),
                ({"Position": "SPECTRUM"}, "is a SPECTRUM, not a SCALAR"),
                ({"gpioFlags": "SCALAR"}, "Standa"),
                (None, "cannot be checked: %s is not exported" % name)):
            with self.subTest(attrs=attrs):
                HARDWARE[name] = attrs
                dv = self.motor()
                self.assertIsNone(dv.clientsource)
                self.assertEqual(dv.group, "__CLIENT__")
                self.assertIn(message, dv.clientmessage)
        # counts of all channels of a SIS3820Scaler
        HARDWARE["haspp08:10000/p08/dev/exp.04"] = {"Counts": "SPECTRUM"}
        self.assertIn("SPECTRUM",
                      self.channel("sis3820", None).clientmessage)

    def test_zero_dimensional_channel(self):
        # the accumulated value only with the last reading
        pool = dict(POOL)
        pool[HOST + "/exp_c04"] = (
            "expchan/hasyadc/4", "ZeroDExpChannel", ["Value"], None)
        pool[HOST + "/temp_ap"] = (
            POOL[HOST + "/temp_ap"][0], "ZeroDExpChannel") \
            + POOL[HOST + "/temp_ap"][2:]
        self.dproxy.side_effect = proxies(pool)
        for kind in ("Average", "Sum", "Integral", "Last"):
            with self.subTest(kind=kind):
                last = kind == "Last"
                self.channel("tip850adc", "Value" if last else None,
                             {"Conversion": 1, "AccumulationType": kind})
                EXTRA[HOST + "/temp_ap"] = {"AccumulationType": kind}
                dv = self.temp_ap()
                dv.findAttribute(HOST, False, True)
                self.assertEqual(dv.clientsource is not None, last)
        self.assertEqual(dv.clientsettings, ["AccumulationType", "Formula"])

    def test_reasons(self):
        # a stopped pool is not a missing alias
        dproxy = proxies(POOL)

        def stopped(name):
            dp = dproxy(name)
            dp.info.side_effect = RuntimeError("not exported\nlong text")
            dp.get_attribute_list.side_effect = RuntimeError("not exported")
            return dp
        self.dproxy.side_effect = stopped
        self.assertEqual(self.motor().clientmessage,
                         "the pool motor sl1h is not available: not exported")
        dv = self.device("exp_c04", "sis3820", "p08/counter/exp.04",
                         "exp_c04")
        dv.findAttribute(HOST, False, True)
        self.assertEqual(dv.clientmessage,
                         "the pool channel is not available: not exported")
        pool = {HOST + "/exp_c04": ("a/b/c", "CTExpChannel", ["State"], None)}
        self.dproxy.side_effect = proxies(pool)
        dv.findAttribute(HOST, False, True)
        self.assertEqual(dv.clientmessage,
                         "the pool channel: Missing attribute: Value")
        self.assertIn("no pool motor: no device", self.motor().clientmessage)
        # the description of a tango error
        error = Exception(MagicMock(desc="device not found\nmore"))
        self.assertEqual(Device._errorText(error), "device not found")

    def test_module_table(self):
        # each module of the table has a direct attribute
        for module in Device.DIRECTMODULES:
            self.assertTrue(nxscreator.moduleAttributes[module][1])

    def test_unsupported_module(self):
        dv = self.device("roi", "amptekroi", "p08/mca/exp.01/1")
        dv.findAttribute(HOST, False, True)
        self.assertEqual(dv.attribute, "CountsRoI1")
        self.assertEqual(dv.clientmessage,
                         "the module amptekroi is not supported")
        dv = self.device("roi", "amptekroi", "p08/mca/exp.01/1")
        dv.findAttribute(HOST, False)
        self.assertIsNone(dv.clientmessage)

    def test_motor_without_port(self):
        # the writer uses the host only with its port
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "sl1h",
                         "stepping_motor", hostname="haspp08")
        dv.findAttribute(HOST, True, True)
        self.assertIsNotNone(dv.clientsource)
        self.assertEqual((dv.host, dv.port), ("haspp08", "10000"))

    def test_sardana_name_of_pseudo_motor(self):
        # not the motor with the device name
        dv = self.device("sl1h", "oms58", "p08/motor/exp.04", "psl",
                         "stepping_motor")
        dv.findAttribute(HOST, True, True)
        self.assertIsNone(dv.clientsource)
        self.assertEqual(dv.clientmessage,
                         "psl is a PseudoMotor, not a pool motor")

    def test_options(self):
        # --client as a prefix of --clientlike before --client-source
        for args, like, source in (
                ([], False, False),
                (["--client"], True, False),
                (["--clientlike"], True, False),
                (["-c"], True, False),
                (["--client-source"], False, True)):
            with self.subTest(args=args):
                parser = NXSArgParser()
                runner = OnlineDS(parser)
                runner.create()
                options = parser.parse_args(args)
                self.assertEqual(options.oldclientlike, like)
                self.assertEqual(options.clientsource, source)

    def test_note_of_motors(self):
        xml = ('<?xml version="1.0"?><hw><device><name>temp_ap</name>'
               '<type>counter</type><module>tangoattributectctrl</module>'
               '<device>p08/eurotherm2604/01</device><control>tango</control>'
               '<hostname>haspp08</hostname></device><device>'
               '<name>sl1h</name>'
               '<type>stepping_motor</type><module>oms58</module>'
               '<device>p08/motor/exp.04</device><control>tango</control>'
               '<hostname>haspp08</hostname></device></hw>')
        for clientsource in (True, False):
            with self.subTest(clientsource=clientsource):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    datasources, _ = self.onlineds(
                        clientsource, xml, printouts=True)
                for text in ("NOTE: run onlineds", "Offset, Sign of: sl1h",
                             "Formula of: temp_ap"):
                    self.assertEqual(text in out.getvalue(), clientsource)
                device = et.fromstring(datasources["sl1h"]).find(
                    "datasource/device")
                self.assertEqual(device.get("port"),
                                 "10000" if clientsource else None)

    def test_tangoattribute_of_pool_element(self):
        # a TangoAttribute of the pool element itself: reported
        self.dproxy.side_effect = proxies(withTangoAttribute(
            "expchan/tangoattributectctrl/35/value"))
        dv = self.temp_ap()
        dv.findAttribute(HOST, False, True)
        self.assertIsNone(dv.clientsource)
        self.assertIsNone(dv.direct)
        self.assertEqual(dv.clientmessage,
                         "the direct tango attribute is the pool element")

    def test_pseudo_motor_alias(self):
        # a pseudo motor with the alias is not the pool motor of the device
        dv = self.device("psl", "oms58", "p08/motor/exp.05", "psl",
                         "stepping_motor")
        dv.findAttribute(HOST, False, True)
        self.assertIsNone(dv.clientsource)
        self.assertEqual(dv.clientmessage,
                         "psl is a PseudoMotor, not a pool motor")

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

    def onlineds(self, clientsource, xml=None, printouts=False):
        xml = xml or (
               '<?xml version="1.0"?><hw><device>'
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
            creator = OnlineDSCreator(options, [fl.name], printouts=printouts)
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
