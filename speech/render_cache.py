"""Content-addressed render caches. No speech models are imported here."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import os
import tempfile


def inputs_hash(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def file_hash(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def runtime_versions(packages):
    result = {}
    for package in packages:
        try:
            result[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            result[package] = None
    return result


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_manifest(path, fingerprint, artifacts, **extra):
    # The manifest is the last write, so an interrupted render is never a cache hit.
    records = {name: {'sha256': file_hash(file), 'bytes': Path(file).stat().st_size}
               for name, file in artifacts.items()}
    value = {**extra, 'inputs_hash': fingerprint, 'artifacts': records}
    atomic_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    return value


def valid_artifacts(manifest, fingerprint, artifacts):
    try:
        value = json.loads(Path(manifest).read_text(encoding='utf-8'))
        if value.get('inputs_hash') != fingerprint:
            return False
        for name, path in artifacts.items():
            record = value['artifacts'][name]
            if Path(path).stat().st_size != record['bytes'] or file_hash(path) != record['sha256']:
                return False
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def load_segment(path, fingerprint):
    if valid_artifacts(str(path) + '.json', fingerprint, {'audio': path}):
        return Path(path).read_bytes()
    return None


def save_segment(path, fingerprint, data):
    atomic_bytes(path, data)
    write_manifest(str(path) + '.json', fingerprint, {'audio': path})


class FileHashes:
    """Avoid rereading a large model for every line, while noticing file changes."""
    def __init__(self):
        self.cache = {}

    def __call__(self, path):
        path = Path(path).resolve()
        stat = path.stat()
        signature = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
        cached = self.cache.get(path)
        if cached is None or cached[0] != signature:
            self.cache[path] = (signature, file_hash(path))
        return self.cache[path][1]
