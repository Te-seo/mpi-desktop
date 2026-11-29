"""Public call behavior at the Python / PyO3 boundary."""
import struct
from unittest.mock import patch

import pytest

from mpi import api
from mpi.android import axml, backend
from mpi.android._reference import axml as reference
from tests.test_axml import _TYPE_REFERENCE, _TYPE_STRING, _axml, _minimal_arsc, _utf8_string_pool


def test_public_result_types_and_large_resource_ids():
    resource = 0x7F010000
    manifest = _axml(_TYPE_REFERENCE, resource, 0xFFFFFFFF)
    table = _minimal_arsc("네이버")
    value = axml.parse_application_label(axml=manifest)
    assert type(value) is int and value == resource
    for value in (resource, resource + 2**32, resource - 2**120):
        name = axml.resolve_resource_string(res_id=value, arsc=table)
        assert type(name) is str and name == "네이버"
    assert axml.resolve_resource_string(arsc=None, res_id=0) is None


@pytest.mark.parametrize(("name","args","kwargs"), [
    ("parse_application_label", (), {}),
    ("parse_application_label", (None,), {}),
    ("parse_application_label", (), {"unexpected": b""}),
    ("parse_application_label", ([1] * 20,), {}),
    ("resolve_resource_string", (None, 1), {}),
    ("resolve_resource_string", (b"", 1), {"res_id": 2}),
    ("resolve_resource_string", (_minimal_arsc("App"), "bad"), {}),
])
def test_public_exception_type_and_message(name, args, kwargs):
    with pytest.raises(Exception) as expected:
        getattr(reference, name)(*args, **kwargs)
    with pytest.raises(type(expected.value)) as actual:
        getattr(axml, name)(*args, **kwargs)
    assert type(actual.value) is type(expected.value)
    assert str(actual.value) == str(expected.value)


def test_lazy_labels_through_bulk_ipc():
    resource = 0x7F010000
    fixtures = {
        "/inline.apk": {"AndroidManifest.xml": _axml(_TYPE_STRING, 3, 3)},
        "/ref.apk": {"AndroidManifest.xml": _axml(_TYPE_REFERENCE, resource, 0xFFFFFFFF),
                     "resources.arsc": _minimal_arsc("네이버")},
        "/empty.apk": {"AndroidManifest.xml": b""},
    }
    def extract(command, **_):
        _, _, apk, member = command.split()
        return fixtures[apk][member]

    requests = [{"package": path[1:-4], "apk_path": path} for path in fixtures]
    with patch.object(backend.adb, "exec_out", side_effect=extract) as adb, \
         patch.object(backend, "_label_cache_read", return_value=None), \
         patch.object(backend, "_label_cache_write"):
        result = api._dispatch({"id": "fixture", "command": "fetch_app_labels", "payload": {
            "platform": "android", "serial": "fixture", "requests": requests}})
    assert result["ok"] and result["result"]["labels"] == {"inline": "MyApp", "ref": "네이버", "empty": None}
    assert adb.call_count == 4


def test_locale_preference_and_equal_score_order():
    # Reuse the existing fixture's headers with three configurations of the same entry.
    original = _minimal_arsc("base")
    package = 12 + struct.unpack_from("<I", original, 16)[0]
    header_size = struct.unpack_from("<H", original, package + 2)[0]
    header = bytearray(original[package:package + header_size])
    def chunk(language, index):
        data = bytearray(original[package + header_size:])
        data[28:30] = language
        struct.pack_into("<I", data, len(data) - 4, index)
        return data

    pool = _utf8_string_pool(["한국어", "English", "First default", "Second default"])
    configurations = b"".join(chunk(lang, i) for i, lang in enumerate((b"ko", b"en", b"\0\0", b"\0\0")))
    struct.pack_into("<I", header, 4, len(header) + len(configurations))
    data = bytearray(original[:12]) + pool + header + configurations
    struct.pack_into("<I", data, 4, len(data))
    assert axml.resolve_resource_string(bytes(data), 0x7F010000) == "First default"


@pytest.mark.parametrize("stride_count,expected", [(7,"alias target"), (8,None)])
def test_alias_lookup_limit(stride_count, expected):
    # N aliases followed by a string require N+1 lookups.
    original = _minimal_arsc("alias target")
    package = 12 + struct.unpack_from("<I", original, 16)[0]
    start = package + struct.unpack_from("<H", original, package + 2)[0]
    header = bytearray(original[:start + 48])
    count = stride_count + 1
    struct.pack_into("<II", header, start + 12, count, 48 + 4 * count)
    data = header + b"".join(struct.pack("<I", 16*i) for i in range(count))
    for i in range(count):
        kind, value = (_TYPE_REFERENCE, 0x7F010001+i) if i < stride_count else (_TYPE_STRING, 0)
        data += struct.pack("<HHIHBBI", 8, 0, 0, 8, 0, kind, value)
    for pos in (0, package, start):
        struct.pack_into("<I", data, pos + 4, len(data) - pos)
    assert reference.resolve_resource_string(bytes(data), 0x7F010000) == expected
    assert axml.resolve_resource_string(bytes(data), 0x7F010000) == expected
