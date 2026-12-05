"""Lecture bornée des images du fil, sous la seule racine attribuée au compte."""
import os
import stat
from pathlib import Path

TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}
MAX_BYTES = 10 * 1024 * 1024


def read(root: Path, raw: str) -> tuple[bytes, str] | None:
    if not raw.startswith("/") or len(raw) > 1024 or "\0" in raw:
        return None
    if any(part in ("", ".", "..") for part in raw[1:].split("/")):
        return None
    try:
        relative = Path(raw).relative_to(root)
    except ValueError:
        return None
    ctype = TYPES.get(relative.suffix.lower())
    if ctype is None:
        return None
    # Ouvrir chaque niveau par son descripteur : aucun lien n'est suivi, même en cas de renommage concurrent.
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    dir_flags = os.O_PATH | os.O_NOFOLLOW | os.O_DIRECTORY | os.O_CLOEXEC
    directory = None
    try:
        directory = os.open("/", dir_flags)
        for part in (*root.parts[1:], *relative.parts[:-1]):
            child = os.open(part, dir_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(relative.name, flags | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_BYTES:
                return None
            data = file.read(MAX_BYTES + 1)
        return (data, ctype) if len(data) <= MAX_BYTES else None
    except OSError:
        return None
    finally:
        if directory is not None:
            os.close(directory)
