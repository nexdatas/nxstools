===========
nxsvalidate
===========

Description
-----------

The nxsvalidate is a command-line tool validating XML configurations of the
NeXus Data Writer, i.e. components, datasources and merged configurations of
the NeXus Configuration Server.

The configurations are checked by the RELAX NG schema
``nxstools/schemas/nxsconfig.rng``, which describes the NXDL tags and their
extensions, i.e. strategies, datasources, filters, chunks and virtual
datasets, and by checks of

* type names of fields and attributes,
* required tags of the built-in datasources, e.g. ``<record>`` of CLIENT or
  ``<device>`` and ``<record>`` of TANGO datasources,
* ranks of dimensions and indices of their ``<dim>`` tags,
* STEP strategies without datasources (warnings).

Placeholders of the Configuration Server and nxscreate, e.g.
``$datasources.name``, ``$var.name`` or ``$(name)``, are accepted as values.
With ``--strict`` they are reported as errors, i.e. a merged configuration
is checked.

With ``--nexus`` the groups and fields are also checked against the NeXus
base classes, see `NeXus base classes`_ below.

With ``--dialect pninexus`` the type names of libpninexus are checked and
the elements which are not created by its XML builder, i.e. links with
target datasources and virtual datasets with maps filled during the scan,
are reported as warnings.

Synopsis
--------

.. code::

    usage: nxsvalidate [-h] [-d {nexdatas,pninexus}] [-s] [-q] [-n] [--nxdl DIR]
                       [--nxdl-version VERSION] [--nxdl-cache DIR]
                       file [file ...]

    Validates XML configurations of the NeXus Data Writer, i.e. components,
    datasources and merged configurations.

    positional arguments:
      file                  XML files, '-' for the standard input

    options:
      -h, --help            show this help message and exit
      -d, --dialect {nexdatas,pninexus}
                            program creating the files: nexdatas, i.e. the
                            NeXus Data Writer (default), or pninexus
      -s, --strict          merged configuration, i.e. placeholders like
                            $datasources.name have to be substituted
      -q, --quiet           print only errors
      -n, --nexus           check groups and fields against the NeXus base
                            classes (warnings), downloaded on the first use
                            into the cache
      --nxdl DIR            directory of the NeXus definitions, e.g. a checkout
                            of https://github.com/nexusformat/definitions,
                            implies --nexus
      --nxdl-version VERSION
                            release of the NeXus definitions
                            (default: v2026.01)
      --nxdl-cache DIR      cache directory of the NeXus definitions
                            (default: ~/.cache/nxstools/nxdl)

    examples:
      nxsvalidate mycomponent.xml mydatasource.xml
      nxsvalidate --strict --dialect pninexus configuration.xml
      nxsconfig merge mycomponent | nxsvalidate --strict -
      nxsvalidate --nexus mycomponent.xml
      nxsvalidate --nxdl ~/definitions mycomponent.xml

The exit status is 1 if any of the files has errors, otherwise 0.

Example output
--------------

.. code::

    $ nxsvalidate mydetector.xml
    mydetector.xml: error: line 7: Element strategy failed to validate attributes
    mydetector.xml: error: line 9: TANGO datasource 'pilatus' without the <device> tag
    mydetector.xml: warning: line 14: STEP strategy of field 'mode' without a datasource

NeXus base classes
------------------

With ``--nexus`` or ``--nxdl`` the groups and fields are checked against the
base classes of the `NeXus definitions
<https://github.com/nexusformat/definitions>`__. The following warnings are
reported:

* unknown base classes, e.g. ``NXdetecter``,
* child groups which are not defined in the base class of their parent;
  subclasses are accepted, e.g. an ``NXelectron_detector`` for
  an ``NXdetector``, as well as all components, i.e. subclasses of
  ``NXcomponent`` like ``NXslit`` or ``NXelectronanalyzer``, in
  an ``NXinstrument``,
* fields which are not defined in the base class of their group, unless the
  class allows extra fields, e.g. ``NXdata`` or ``NXcollection``,
* types of fields which do not fit their NXDL types, e.g. ``NX_CHAR`` for
  an ``NX_FLOAT`` field,
* static values of fields which are not in their enumerations,
* deprecated base classes, groups and fields.

Groups and fields with placeholders in their names or types are skipped.
Base classes are not exhaustive, so the warnings point to possible
misspellings rather than to errors.

The definitions are read from a local checkout given by ``--nxdl``.
Otherwise the base classes of the release given by ``--nxdl-version`` are
downloaded on the first use into the cache directory, i.e.
``$XDG_CACHE_HOME/nxstools/nxdl`` or ``~/.cache/nxstools/nxdl``.

Python API
----------

.. code:: python

    from nxstools.nxsvalidator import validate, is_valid

    for message in validate(xml, dialect="nexdatas", strict=False):
        print(message.level, message.line, message.text)

    from nxstools import nxsnxdl

    nxdl = nxsnxdl.load()           # or nxsnxdl.load("/path/to/definitions")
    messages = validate(xml, nxdl=nxdl)
