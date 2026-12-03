"""Find and import every module of a package.

This is how new agents, plug-ins and CLI commands are picked up without editing any list:
a new module dropped into the right package is imported here, and registers itself.
"""

import importlib
import pkgutil
from types import ModuleType


def import_submodules(package_name: str) -> list[ModuleType]:
    """Import a package and each of its direct submodules, sorted by module name.

    Importing twice is harmless: Python caches modules, so the second import is a no-op.
    """
    package = importlib.import_module(package_name)
    names = sorted(info.name for info in pkgutil.iter_modules(package.__path__))
    return [importlib.import_module(f"{package_name}.{name}") for name in names]
