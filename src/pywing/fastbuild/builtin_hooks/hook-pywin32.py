"""Built-in hook for the pywin32 distribution.

The pruner keeps ``pywintypes`` and ``pythoncom`` implicitly; declaring them
here also documents the python-level dependencies for dependency resolution.
Dynamic win32com modules are kept conditionally by ``fastbuild.prune`` when
the application actually imports win32com.
"""

hidden_imports = ["pywintypes", "pythoncom"]
