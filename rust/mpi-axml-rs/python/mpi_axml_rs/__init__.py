"""PyO3 bindings for the Android APK label reader."""

from . import _native


def parse_application_label(axml: bytes) -> str | int | None:
    """Return an inline application label, its resource ID, or None."""
    if type(axml) is bytes or axml is None:
        return _native.parse_application_label(axml)
    # Preserve the original duck-typed behavior for custom sequences and buffer objects.
    from mpi.android._reference.axml import parse_application_label as reference
    return reference(axml)


def resolve_resource_string(arsc: bytes, res_id: int) -> str | None:
    """Resolve a resource ID, preferring the default configuration."""
    if (type(arsc) is bytes or arsc is None) and type(res_id) is int:
        return _native.resolve_resource_string(arsc, res_id)
    from mpi.android._reference.axml import resolve_resource_string as reference
    return reference(arsc, res_id)


__all__ = ["parse_application_label", "resolve_resource_string"]
