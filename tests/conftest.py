import sys
from pathlib import Path


# Tests live under `lucidpie/tests/`, but the package root is the `lucidpie/` directory
# itself. When running pytest from inside that directory, Python won't be able to
# resolve `import lucidpie...` unless the *parent* directory is on sys.path.
_PKG_PARENT = Path(__file__).resolve().parents[2]
if str(_PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(_PKG_PARENT))

