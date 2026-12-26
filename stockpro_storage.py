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


def portfolio_path(folder, uid):
    import hashlib
    # Distinct addresses can have identical punctuation-stripped prefixes.
    identity = hashlib.sha256(uid.encode('utf-8')).hexdigest()
    return folder / ('userdata_' + identity + '.json')


def valid_portfolio(data):
    """A restore file contains only the three portfolio collections."""
    import re
    if not isinstance(data, dict) or set(data) != {'trades', 'watchlist', 'notes'}:
        return False
    for collection in data.values():
        if not isinstance(collection, dict):
            return False
        for sym in collection:
            if not re.fullmatch(r'[a-zA-Z0-9&.+_-]{1,64}', sym) or sym in ('__proto__', 'prototype', 'constructor'):
                return False
    for sym, item in data['watchlist'].items():
        if not isinstance(item, dict) or item.get('sym') != sym:
            return False
        price = item.get('price')
        if price is not None and (type(price) not in (float, int) or not 0 <= price < 1e15):
            return False
    for entries in data['trades'].values():
        if not isinstance(entries, list):
            return False
        for t in entries:
            if not isinstance(t, dict) or t.get('type') not in ('BUY', 'SELL'):
                return False
            if type(t.get('qty')) is not int or not 0 < t['qty'] <= 2**53-1:
                return False
            if type(t.get('price')) not in (float, int) or not 0 < t['price'] < 1e15:
                return False
            if not isinstance(t.get('date'), str) or not isinstance(t.get('logged',''), str):
                return False
    return all(isinstance(n, str) for n in data['notes'].values())
