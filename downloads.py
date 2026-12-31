import hashlib
import subprocess


def verify(path, size, digest):
    if not path.is_file() or (size is not None and path.stat().st_size != size):
        return False
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest() == digest


def fetch(path, url, digest, size=None):
    if path.exists():
        if not verify(path, size, digest):
            raise ValueError(f"Ошибка проверки {path}. Переместите повреждённый файл.")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".part")
    if size is None or not partial.exists() or partial.stat().st_size < size:
        subprocess.run(["curl", "-fL", "--retry", "3", "--continue-at", "-",
                        "--progress-bar", "-o", str(partial), url], check=True)
    if not verify(partial, size, digest):
        raise ValueError(f"Ошибка проверки {partial}. Переместите повреждённый файл.")
    partial.replace(path)
