"""Storage version "local": files on disk under settings.runs_dir."""

from pathlib import Path

from project.plugins.registry import register_storage
from project.settings import Settings


class LocalStorage:
    """Keeps run files in a folder on this computer."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def save(self, path: str, data: bytes) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def load(self, path: str) -> bytes:
        return (self.root / path).read_bytes()

    def exists(self, path: str) -> bool:
        return (self.root / path).exists()

    def local_path(self, path: str) -> Path:
        # Absolute, because Docker mounts need it.
        target = (self.root / path).resolve()
        # Only the parent folders: git clone wants its target not to exist yet.
        target.parent.mkdir(parents=True, exist_ok=True)
        return target


@register_storage("local")
def make_local_storage(settings: Settings) -> LocalStorage:
    return LocalStorage(settings.runs_dir)
