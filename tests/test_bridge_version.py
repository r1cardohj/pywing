from __future__ import annotations

from pywing import __version__
from pywing.bridge import BRIDGE_PROTOCOL_VERSION, bridge_source


def test_bridge_source_renders_runtime_compatibility_metadata() -> None:
    source = bridge_source()
    assert f'pywingVersion: "{__version__}"' in source
    assert f"protocolVersion: {BRIDGE_PROTOCOL_VERSION}" in source
    assert "__PYWING_VERSION__" not in source
    assert "__PYWING_PROTOCOL_VERSION__" not in source


def test_bridge_protocol_version_is_a_positive_integer() -> None:
    assert isinstance(BRIDGE_PROTOCOL_VERSION, int)
    assert BRIDGE_PROTOCOL_VERSION > 0
