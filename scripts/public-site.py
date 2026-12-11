"""Verify and package the public site, or serve its isolated local snapshot."""

import argparse
from base64 import b64encode
from functools import partial
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'templates/public-files.txt'
HEADER_POLICY = ROOT / 'templates/site-headers.json'
PUBLIC_ROOTS = (
    'CNAME', 'about', 'assets', 'cases', 'en', 'fonts', 'fonts-test',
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


class InlineScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.hashes = set()

    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            attributes = dict(attrs)
            self.active = 'src' not in attributes and attributes.get('type', '').lower() in {
                '', 'module', 'text/javascript', 'application/javascript'
            }

    def handle_endtag(self, tag):
        if tag == 'script':
            self.active = False

    def handle_data(self, data):
        if self.active and data.strip():
            self.hashes.add(b64encode(sha256(data.encode('utf-8')).digest()).decode('ascii'))


def csp_value(policy):
    hashes = ' '.join(f"'sha256-{digest}'" for digest in policy['script_sha256'])
    return '; '.join([*policy['csp'], f"script-src 'self' {hashes}".rstrip()])


def response_headers(policy):
    return {**policy['headers'], 'Content-Security-Policy': csp_value(policy) + "; frame-ancestors 'none'"}


def protect_html(text, entry, policy):
    parser = InlineScripts()
    parser.feed(text)
    parser.close()
    unknown = parser.hashes - set(policy['script_sha256'])
    if unknown:
        raise ValueError(f'Inline script not approved in site-headers.json: {entry}: {", ".join(sorted(unknown))}')
    meta = (
        f'<meta http-equiv="Content-Security-Policy" content="{escape(csp_value(policy), quote=True)}" />\n'
        f'<meta name="referrer" content="{escape(policy["headers"]["Referrer-Policy"], quote=True)}" />'
    )
    protected, inserted = re.subn(r'<meta\s+charset\s*=\s*[^>]+>',
                                  lambda match: match[0] + '\n    ' + meta, text, count=1, flags=re.I)
    if not inserted:
        raise ValueError(f'Missing charset declaration: {entry}')
    return protected


def package(files, output, policy):
    output.mkdir()
    try:
        for entry in files:
            target = output / entry
            target.parent.mkdir(parents=True, exist_ok=True)
            source_fd = os.open(ROOT / entry, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(source_fd, 'rb') as source, target.open('xb') as destination:
                if target.suffix == '.html':
                    text = source.read().decode('utf-8').replace('\r\n', '\n').replace('\r', '\n')
                    destination.write(protect_html(text, entry, policy).encode('utf-8'))
                else:
                    shutil.copyfileobj(source, destination)
    except Exception:
        shutil.rmtree(output)
        raise


class PreviewHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, headers, **kwargs):
        self.response_headers = headers
        super().__init__(*args, **kwargs)

    def end_headers(self):
        for name, value in self.response_headers.items():
            self.send_header(name, value)
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)
        return None


def serve(files, port, policy):
    with TemporaryDirectory(prefix='cinazes-preview-') as temp:
        output = Path(temp) / 'site'
        package(files, output, policy)
        headers = response_headers(policy)
        del headers['Strict-Transport-Security']
        handler = partial(PreviewHandler, directory=output, headers=headers)
        with ThreadingHTTPServer(('127.0.0.1', port), handler) as server:
            print(f'Preview of {len(files)} approved files at http://127.0.0.1:{port}/', flush=True)
            server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--output', type=Path, help='build into a directory that does not exist')
    mode.add_argument('--serve', action='store_true', help='serve a snapshot from a temporary directory')
    mode.add_argument('--headers', action='store_true', help='print proposed HTTPS edge headers as JSON')
    parser.add_argument('--port', type=int, default=8000, help='local preview port (default: 8000)')
    args = parser.parse_args()
    try:
        policy = json.loads(HEADER_POLICY.read_text(encoding='utf-8'))
        if args.headers:
            print(json.dumps(response_headers(policy), indent=2))
            return
        files = verify_files()
        if args.serve:
            serve(files, args.port, policy)
        elif args.output:
            package(files, args.output, policy)
            print(f'Packaged {len(files)} approved files into {args.output}')
        else:
            print(f'Verified {len(files)} approved public files')
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
