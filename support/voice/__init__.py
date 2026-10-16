"""Realtime support, with provider-independent state and authorization."""
import os
import sys
from pathlib import Path

# Python 3.8+ needs an explicit DLL directory for the venv-local C++ runtime.
_dll_directory = None
if sys.platform == "win32":
    scripts = Path(sys.executable).parent
    if (scripts / "msvcp140.dll").exists():
        _dll_directory = os.add_dll_directory(str(scripts))
