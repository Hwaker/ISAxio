"""Generate or check SHA-256 checksums for a local release (Python 3.10+)."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / 'SHA256SUMS.txt'
DIRS = {'public', 'data', 'benchmark', 'evidence', 'docs', 'reference', 'tests', 'tools', 'app', 'artifacts'}
SKIP_DIRS = {'venv', '.venv', '__pycache__', '.git', '.pytest_cache', '.mypy_cache', 'node_modules'}
EXT = {'.py', '.md', '.txt', '.json', '.csv', '.log', '.html', '.css', '.js', '.svg', '.png', '.jpg', '.jpeg', '.webp', '.mmd', '.dot', '.toml', '.ini', '.cfg', '.yaml', '.yml'}


def included(path):
    rel = path.relative_to(ROOT)
    if any(p.startswith('.') or p.lower() in SKIP_DIRS for p in rel.parts):
        return False
    if any(p.is_symlink() for p in [path, *path.parents] if p != ROOT and ROOT in p.parents):
        return False
    if path == MANIFEST:
        return False
    if len(rel.parts) == 1:
        return path.name in {'VERSION', 'config.example.env'} or path.suffix.lower() in {'.py', '.md', '.txt'}
    return rel.parts[0] in DIRS and path.suffix.lower() in EXT


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def generate():
    paths = sorted((p for p in ROOT.rglob('*') if p.is_file() and included(p)), key=lambda p: p.relative_to(ROOT).as_posix())
    lines = [f'{sha256(p)}  {p.relative_to(ROOT).as_posix()}\n' for p in paths]
    with MANIFEST.open('w', encoding='utf-8', newline='\n') as f:
        f.writelines(lines)
    print(f'Created SHA256SUMS.txt: {len(paths)} files')
    print(f'Manifest SHA-256: {sha256(MANIFEST)}')
    return 0


def verify():
    if not MANIFEST.is_file():
        print('Missing SHA256SUMS.txt. Run: python verify_release.py --generate')
        return 1
    total = failed = 0
    seen = set()
    for line in MANIFEST.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():
            continue
        total += 1
        try:
            expected, name = line.split('  ', 1)
            rel = PurePosixPath(name)
            if len(expected) != 64 or any(c not in '0123456789abcdef' for c in expected.lower()) or rel.is_absolute() or '..' in rel.parts or '\\' in name or ':' in name or name in seen:
                raise ValueError('invalid manifest entry')
            seen.add(name)
            path = ROOT.joinpath(*rel.parts)
            if not path.is_file() or not path.resolve().is_relative_to(ROOT) or sha256(path) != expected.lower():
                raise ValueError('missing file or checksum mismatch')
        except (OSError, ValueError) as e:
            failed += 1
            print(f'FAIL: {line} ({e})')
    if not total:
        print('Empty manifest')
        return 1
    print(f'OK: {total - failed}/{total} files; failed: {failed}')
    print(f'Manifest SHA-256: {sha256(MANIFEST)}')
    return int(failed != 0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generate', action='store_true', help='Create a new manifest from the current release files')
    args = parser.parse_args()
    raise SystemExit(generate() if args.generate else verify())
