"""Application state, kept outside the source checkout."""
import json
import os
from pathlib import Path
import secrets
import tempfile


def data_directory():
    custom = os.getenv("STOCKPRO_DATA_DIR", "").strip()
    folder = Path(custom).expanduser() if custom else Path.home() / ".stock-analyzer-pro"
    folder = folder.resolve()
    if folder == Path(__file__).resolve().parent:
        raise ValueError("Use a separate directory for STOCKPRO_DATA_DIR")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def session_key(folder):
    configured = os.getenv("STOCKPRO_SECRET_KEY", "").strip()
    if configured:
        return configured
    path = folder / ".secret_key"
    if not path.exists():
        # Publish a complete file once, even when two workers start together.
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
            f.write(secrets.token_hex(32).encode("ascii"))
        try:
            os.link(f.name, path)
        except FileExistsError:
            pass
        finally:
            os.unlink(f.name)
    key = path.read_text(encoding="utf-8").strip()
    if not key:
        raise RuntimeError("Session key file is empty")
    return key


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def write_json(path, data):
    # Never replace a complete record with a half-written file.
    path = Path(path)
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)
