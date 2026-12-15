"""Unpack a zip safely.

A zip can be built to attack the machine that opens it, so every check runs while extracting,
never after.
"""

import re
import zipfile
import zlib
from pathlib import Path
from uuid import uuid4

from project.ingestion.errors import SourceNotFound, UnsafeArchive
from project.ingestion.files import remove_tree
from project.ingestion.settings import IngestionSettings

CHUNK_BYTES = 64 * 1024
FILE_TYPE_MASK = 0o170000  # the part of a Unix file mode that says what kind of file it is
SYMLINK_TYPE = 0o120000


def extract_zip(zip_path: Path, dest: Path, limits: IngestionSettings) -> None:
    """Unpack the zip into dest, or raise and leave nothing behind."""
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"destination is not empty: {dest}")
    try:
        with zipfile.ZipFile(zip_path) as archive:
            dest.mkdir(parents=True, exist_ok=True)
            _extract_members(archive, dest, limits)
        _strip_top_folder(dest)
    except zipfile.BadZipFile as error:
        remove_tree(dest)
        raise SourceNotFound(f"not a valid zip file: {zip_path}") from error
    except (RuntimeError, zlib.error) as error:  # password-protected, or damaged data
        remove_tree(dest)
        raise SourceNotFound(f"could not unpack {zip_path}: {error}") from error
    except Exception:  # UnsafeArchive, or a file the disk refuses
        remove_tree(dest)
        raise


def _extract_members(archive: zipfile.ZipFile, dest: Path, limits: IngestionSettings) -> None:
    """Write every file of the archive into dest, checking each one first."""
    max_bytes = limits.max_unzipped_mb * 1024 * 1024
    file_count = 0
    total_bytes = 0
    for info in archive.infolist():
        if info.is_dir():
            continue  # folders are created when a file needs them
        file_count += 1
        if file_count > limits.max_files:
            raise UnsafeArchive(f"more than {limits.max_files} files")
        target = _safe_target(info, dest)
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(info) as packed, target.open("wb") as unpacked:
            # Count the bytes we really get: the sizes in the zip's headers can lie.
            while chunk := packed.read(CHUNK_BYTES):
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise UnsafeArchive(f"unpacks to more than {limits.max_unzipped_mb} MB")
                unpacked.write(chunk)


def _safe_target(info: zipfile.ZipInfo, dest: Path) -> Path:
    """Return where the entry goes, refusing symlinks and anything outside dest."""
    if (info.external_attr >> 16) & FILE_TYPE_MASK == SYMLINK_TYPE:
        raise UnsafeArchive(f"entry '{info.filename}' is a symbolic link")
    name = info.filename.replace("\\", "/")  # Windows treats both as separators
    target = (dest / name).resolve()
    if (
        name.startswith("/")
        or re.match(r"[A-Za-z]:", name)
        or ".." in name.split("/")
        or not target.is_relative_to(dest.resolve())
    ):
        raise UnsafeArchive(f"entry '{info.filename}' would write outside the workspace")
    return target


def _strip_top_folder(dest: Path) -> None:
    """If everything sits in one folder (GitHub's "Download ZIP"), move its contents up."""
    entries = list(dest.iterdir())
    if len(entries) != 1 or not entries[0].is_dir():
        return
    # Rename it first: the folder may hold an item with its own name (django/django/...).
    wrapper = entries[0].rename(dest / f".unwrap-{uuid4().hex}")
    for item in list(wrapper.iterdir()):
        item.rename(dest / item.name)
    wrapper.rmdir()
