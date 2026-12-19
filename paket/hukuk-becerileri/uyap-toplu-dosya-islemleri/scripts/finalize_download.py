import hashlib
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from uyap_batch import checked_path, file_sha256

RESERVED = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", re.IGNORECASE)
STAGING_PREFIX = ".uyap-stage-"


@dataclass(frozen=True)
class DownloadRecord:
    status: str
    relative_path: str
    sha256: str


def _limit(value: str, units: int) -> str:
    return value.encode("utf-16-le")[:units * 2].decode("utf-16-le", errors="ignore").rstrip(" .")


def _safe(value: str, limit: int = 120) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .") or "belge"
    if RESERVED.fullmatch(name.split(".", 1)[0].rstrip()):
        name = f"_{name}"
    suffix = _limit(Path(name).suffix, 24)
    stem = _limit(Path(name).stem, limit - len(suffix.encode("utf-16-le")) // 2)
    return (stem or "belge") + suffix


def _signature(path: Path) -> tuple[int, int, int, int]:
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def finalize_download(
    temp_file: Path, work_root: Path, case_key: str, metadata: dict, *, temp_root: Path | None = None
) -> DownloadRecord:
    """Publish a completed download on Windows. External sources need an explicit temp_root."""
    if os.name != "nt":
        raise OSError("download_publication_requires_windows")
    root = checked_path(work_root, work_root)
    authorized = root if temp_root is None else temp_root
    source = checked_path(authorized, temp_file)
    if not source.is_file() or source.is_relative_to(root / "UYAP"):
        raise ValueError("invalid_download_source")

    key_suffix = hashlib.sha256(case_key.encode("utf-8")).hexdigest()[:24]
    target_dir = checked_path(root, root / "UYAP" / f"{_safe(case_key, 80)}-{key_suffix}")
    target_dir.mkdir(parents=True, exist_ok=True)
    name = Path(_safe(metadata.get("filename") or source.name))
    if name.name.casefold().startswith(STAGING_PREFIX):
        name = Path(f"_{name}")
    original = _signature(source)
    digest = file_sha256(source)
    with tempfile.NamedTemporaryFile(dir=target_dir, prefix=STAGING_PREFIX, suffix=".part",
                                     delete=False) as stream:
        staging = Path(stream.name)
    try:
        shutil.copyfile(checked_path(authorized, source), staging)
        with staging.open("r+b") as stream:
            staged_digest = hashlib.file_digest(stream, "sha256").hexdigest()
            os.fsync(stream.fileno())
        if staged_digest != digest or _signature(checked_path(authorized, source)) != original:
            raise ValueError("download_changed")
        if metadata.get("sha256") is not None and metadata["sha256"] != digest:
            raise ValueError("download_hash_mismatch")

        candidates = [checked_path(root, path) for path in target_dir.iterdir()]
        for existing in candidates:
            if existing.name.casefold().startswith(STAGING_PREFIX) or not existing.is_file():
                continue
            if existing.stat().st_size == original[2] and file_sha256(existing) == digest:
                return DownloadRecord("already_exists", str(existing.relative_to(root)), digest)

        counter = 1
        while True:
            filename = name.name if counter == 1 else f"{name.stem} ({counter}){name.suffix}"
            target = checked_path(root, target_dir / filename)
            try:
                # Windows rename within one directory is atomic and fails if the name exists.
                os.rename(staging, target)
                break
            except FileExistsError:
                counter += 1

        # Keep the source if the downloader resumed writing after verification.
        if _signature(checked_path(authorized, source)) == original:
            source.unlink()
        return DownloadRecord("saved", str(target.relative_to(root)), digest)
    finally:
        staging.unlink(missing_ok=True)
