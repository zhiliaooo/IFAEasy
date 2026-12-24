import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PKG = os.path.join(HERE, "runtime_pkgs")
if os.path.isdir(_PKG) and _PKG not in sys.path:
    sys.path.insert(0, _PKG)

SERVER_NAME = "IFAEasy"
__version__ = "0.1.3"
