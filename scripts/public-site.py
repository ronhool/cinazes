"""Verify the approved site files and optionally prepare a Pages artifact."""

import argparse
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'templates/public-files.txt'
PUBLIC_ROOTS = (
    'CNAME', 'about', 'assets', 'cases', 'fonts', 'fonts-test',
    'index-v2.html', 'index.html', 'lab', 'privacy', 'public', 'research',
    'robots.txt', 'site-header.js', 'sitemap.xml', 'styles.css', 'tools',
    'tools.html',
)


def approved_files():
    entries = MANIFEST.read_text(encoding='utf-8').splitlines()
    files = set(entries)
    if not entries or len(entries) != len(files):
        raise ValueError(f'{MANIFEST.name} is empty or contains duplicate entries')
    for entry in files:
        path = PurePosixPath(entry)
        if (
            not path.parts or path.as_posix() != entry
            or path.parts[0] not in PUBLIC_ROOTS
            or any(part.startswith('.') for part in path.parts)
        ):
            raise ValueError(f'Invalid public path: {entry!r}')
    return files


def verify_files():
    approved = approved_files()
    inventory = subprocess.check_output(
        ['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', *PUBLIC_ROOTS],
        cwd=ROOT,
    )
    present = {os.fsdecode(entry) for entry in inventory.split(b'\0') if entry}
    errors = [f'Not approved: {path!r}' for path in sorted(present - approved)]
    errors.extend(f'Missing from Git inventory: {path!r}' for path in sorted(approved - present))
    for entry in sorted(approved & present):
        path = ROOT
        parts = PurePosixPath(entry).parts
        for index, part in enumerate(parts):
            path /= part
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                errors.append(f'Missing from working tree: {entry!r}')
                break
            is_expected_type = stat.S_ISREG if index == len(parts) - 1 else stat.S_ISDIR
            if not is_expected_type(mode):
                errors.append(f'Not a regular public file or directory: {path.relative_to(ROOT)!s}')
                break
    if errors:
        raise ValueError('\n'.join(errors))
    return sorted(approved)


def package(files, output):
    output.mkdir()
    try:
        for entry in files:
            target = output / entry
            target.parent.mkdir(parents=True, exist_ok=True)
            source_fd = os.open(ROOT / entry, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(source_fd, 'rb') as source, target.open('xb') as destination:
                shutil.copyfileobj(source, destination)
    except Exception:
        shutil.rmtree(output)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='build into a directory that does not exist')
    args = parser.parse_args()
    try:
        files = verify_files()
        if args.output:
            package(files, args.output)
            print(f'Packaged {len(files)} approved files into {args.output}')
        else:
            print(f'Verified {len(files)} approved public files')
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None


if __name__ == '__main__':
    main()
