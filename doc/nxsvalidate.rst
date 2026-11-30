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

With ``--dialect pninexus`` the type names of libpninexus are checked and
the elements which are not created by its XML builder, i.e. links with
target datasources and virtual datasets with maps filled during the scan,
are reported as warnings.

Synopsis
--------

.. code:: bash

	  nxsvalidate [-h] [-d {nexdatas,pninexus}] [-s] [-q] file [file ...]

.. code::

    usage: nxsvalidate [-h] [-d {nexdatas,pninexus}] [-s] [-q] file [file ...]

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

    examples:
      nxsvalidate mycomponent.xml mydatasource.xml
      nxsvalidate --strict --dialect pninexus configuration.xml
      nxsconfig merge mycomponent | nxsvalidate --strict -

The exit status is 1 if any of the files has errors, otherwise 0.

Example output
--------------

.. code::

    $ nxsvalidate mydetector.xml
    mydetector.xml: error: line 7: Element strategy failed to validate attributes
    mydetector.xml: error: line 9: TANGO datasource 'pilatus' without the <device> tag
    mydetector.xml: warning: line 14: STEP strategy of field 'mode' without a datasource

Python API
----------

.. code:: python

    from nxstools.nxsvalidator import validate, is_valid

    for message in validate(xml, dialect="nexdatas", strict=False):
        print(message.level, message.line, message.text)
