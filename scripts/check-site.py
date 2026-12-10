"""Check static HTML references, JavaScript imports and sitemap pages."""
from html.parser import HTMLParser
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

root = Path(__file__).resolve().parents[1]
files = subprocess.check_output(
    ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root,
).decode().split("\0")
errors = []


def check(page, line, href):
    url = urlsplit(href)
    if url.scheme or url.netloc or not url.path:
        return
    path = unquote(url.path)
    target = root / path.lstrip("/") if path.startswith("/") else page.parent / path
    if target.is_dir():
        target /= "index.html"
    if not target.is_file():
        errors.append(f"{page.relative_to(root)}:{line}: missing {href}")


class References(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value and key in {"href", "src", "data-motion-src"}:
                check(self.page, self.getpos()[0], value)
            if value and key == "srcset":
                for option in value.split(","):
                    check(self.page, self.getpos()[0], option.split()[0])


for name in set(files):
    path = root / name
    if path.suffix == ".html" and not name.startswith("templates/"):
        parser = References()
        parser.page = path
        parser.feed(path.read_text())
    if path.suffix == ".js" and not name.startswith("contact-bot/"):
        source = path.read_text()
        for match in re.finditer(r"""(?:\bfrom\s+|\bimport\s*)["'](\.[^"']+)["']""", source):
            check(path, source.count("\n", 0, match.start()) + 1, match[1])

sitemap = root / "sitemap.xml"
for entry in ElementTree.parse(sitemap).findall(".//{*}loc"):
    url = urlsplit(entry.text)
    check(sitemap, 1, url.path)
    page = root / url.path.strip("/") / "index.html"
    if page.is_file() and f'rel="canonical" href="{entry.text}"' not in page.read_text():
        errors.append(f"{page.relative_to(root)}: sitemap canonical mismatch")

if errors:
    raise SystemExit("\n".join(sorted(errors)))
print("HTML references, JavaScript imports and sitemap passed")
