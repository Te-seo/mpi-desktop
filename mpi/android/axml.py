"""Android APK label parsers used by the desktop package selector."""

import sys

try:
    from mpi_axml_rs import parse_application_label, resolve_resource_string
except ModuleNotFoundError as error:
    if error.name != "mpi_axml_rs" or (sys.platform == "win32" and getattr(sys, "frozen", False)):
        raise
    from ._reference.axml import parse_application_label, resolve_resource_string

__all__ = ["parse_application_label", "resolve_resource_string"]
