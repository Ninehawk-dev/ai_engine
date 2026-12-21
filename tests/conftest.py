"""Test setup for the engine on its own: no server, no database, no network."""
import sys

try:
    import pylibdmtx.pylibdmtx  # noqa: F401
except Exception:
    # The DataMatrix library's native DLL is missing on some Windows development machines. reportlab's
    # barcode package imports it when loaded, so give it an empty stand-in. Tests that need a real
    # DataMatrix symbol are not possible there anyway.
    import types
    _stub = types.ModuleType("pylibdmtx.pylibdmtx")
    _stub.encode = _stub.decode = None
    sys.modules["pylibdmtx.pylibdmtx"] = _stub
    import pylibdmtx
    pylibdmtx.pylibdmtx = _stub
