"""Plugin contract.

Built-in plugins are imported from their submodules so packaging tools only
bundle the plugins an app actually uses::

    from pywing.plugins.dialogs import dialogs
    from pywing.plugins.clipboard import clipboard
"""

from __future__ import annotations

from pywing.plugins.base import Plugin, PluginContext, PluginManager

__all__ = ["Plugin", "PluginContext", "PluginManager"]
