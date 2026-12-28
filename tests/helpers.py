"""A small project with made-up packages, so that the tests need no internet."""

import hashlib
import zipfile
from pathlib import Path


def wheel(folder: Path, name: str, tag: str = "py3-none-any", code: str = "") -> Path:
    """Make a real, tiny wheel. uv can install it."""
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{name}-1.0-{tag}.whl"
    info = f"{name}-1.0.dist-info"
    with zipfile.ZipFile(file, "w") as put:
        put.writestr(f"{name}/__init__.py", code or f"name = {name!r}\n")
        put.writestr(f"{info}/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n")
        put.writestr(f"{info}/WHEEL", f"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: {tag}\n")
        put.writestr(f"{info}/RECORD", f"{name}/__init__.py,,\n{info}/METADATA,,\n{info}/WHEEL,,\n")
    return file


def entry(name: str, *files: Path, broken: bool = False, version: str = "1.0", more: str = "") -> str:
    """One package, as uv lists it in the format that is named pylock."""
    lines = [
        f'{{ url = "{file.as_uri()}", size = {file.stat().st_size}, hashes = {{ sha256 = "'
        f'{"0" * 64 if broken else hashlib.sha256(file.read_bytes()).hexdigest()}" }} }},'
        for file in files
    ]
    return (
        f'\n[[packages]]\nname = "{name}"\nversion = "{version}"\n{more}\n'
        "wheels = [\n    " + "\n    ".join(lines) + "\n]\n"
    )


def project(folder: Path, lock: str = "", settings: str = "", git: bool = True) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "small"\nversion = "0.1.0"\nrequires-python = ">=3.12"\n'
        '[build-system]\nrequires = ["uv_build>=0.8"]\nbuild-backend = "uv_build"\n'
    )
    (folder / "uv.lock").write_text('version = 1\nrequires-python = ">=3.12"\n' + lock)
    (folder / "src" / "small").mkdir(parents=True)
    (folder / "src" / "small" / "__init__.py").write_text("answer = 42\n")
    (folder / ".gitignore").write_text(".venv/\n/models/\n")
    if settings:
        (folder / "bindle.toml").write_text(settings)
    if git:
        # The same as "git init", but much quicker.
        for name in ("objects", "refs"):
            (folder / ".git" / name).mkdir(parents=True)
        (folder / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    return folder
