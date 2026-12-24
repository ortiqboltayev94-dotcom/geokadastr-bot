from pathlib import Path, PurePosixPath
import stat
import shutil


def check_archive(archive):
    files = archive.infolist()
    if len(files) > 128 or sum(f.file_size for f in files) > 64 * 1024 * 1024:
        raise ValueError("Arxiv chegarasi 128 ta fayl, ochilganda 64 MB.")
    for entry in files:
        name = entry.filename.replace(chr(92), "/")
        path = PurePosixPath(name)
        if (
            not path.parts
            or path.is_absolute()
            or ".." in path.parts
            or ":" in name
            or stat.S_ISLNK(entry.external_attr >> 16)
        ):
            raise ValueError("Arxivdagi yo‘l yaroqsiz")


def unpack_shapes(archive, directory):
    check_archive(archive)
    root = Path(directory).resolve()
    for entry in archive.infolist():
        dest = (root / entry.filename).resolve()
        if entry.is_dir() or dest.suffix.lower() not in {
            ".shp",
            ".shx",
            ".dbf",
            ".prj",
            ".cpg",
        }:
            continue
        if not dest.is_relative_to(root):
            raise ValueError("Arxivdagi yo‘l yaroqsiz")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(entry) as src, dest.open("xb") as out:
            shutil.copyfileobj(src, out)
