"""Refresh checked-in HTML fragments from templates and the portfolio data."""

import argparse
from html import escape
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'templates/header.html').read_text().rstrip()
FOOTER = (ROOT / 'templates/footer.html').read_text().rstrip()
ITEMS = json.loads((ROOT / 'templates/cases.json').read_text())


def shell(path, previous):
    prefix = '../' * (len(path.parts) - 1) or './'
    home = path == Path('index.html')
    section = path.parts[0]
    brand = re.search(r'<(?:a|div) class="brand"[^>]*>чиназес</(?:a|div)>', previous)[0]
    result = HEADER.replace('{{brand}}', brand).replace('{{root}}', prefix)
    if not home:
        target = f'href="{prefix}{section}/"'
        if section in {'about', 'cases', 'research'}:
            current = ' aria-current="page"' if len(path.parts) == 2 else ''
            result = result.replace(target, f'class="nav-active"{current} {target}')
        if 'nav-trigger nav-active' in previous:
            result = result.replace('class="nav-trigger"', 'class="nav-trigger nav-active"')
    return result


def case_rows():
    rows = []
    for i, item in enumerate(ITEMS):
        previous = ITEMS[i - 1] if i else {}
        following = ITEMS[i + 1] if i + 1 < len(ITEMS) else {}
        title = item['title']
        archived = item['status'] == 'Архив'
        href = item['href']
        viewable = item['status'] == 'Смотреть ↗' and bool(href and href != '#')
        preview = item.get('preview') if not viewable else None
        classes = ['cases-row']
        for condition, names in [
            (previous.get('year') != item['year'], ['is-year-start']),
            (title in (previous.get('title'), following.get('title')), ['cases-row--related']),
            (title == following.get('title') and title != previous.get('title'), ['cases-row--group-start']),
            (archived, ['is-archive']),
            (item['status'] == 'Скоро', ['is-soon']),
            (preview, ['is-previewable']),
            (item.get('keepYear'), ['cases-row--keep-year']),
            (viewable, ['is-viewable', 'is-link']),
        ]:
            if condition:
                classes.extend(names)
        attrs = [
            f'class="{" ".join(classes)}"',
            f'data-category="{escape(",".join(item["category"]))}"',
            f'data-archive="{str(archived).lower()}"',
        ]
        if archived:
            attrs.append('hidden')
        project = escape(title)
        status = escape(item['status'])
        if viewable:
            external = ' target="_blank" rel="noopener noreferrer"' if href.startswith('http') else ''
            project = f'<a class="cases-row__project-link" href="{escape(href)}"{external}>{project}</a>'
            status = '<span class="cases-row__status-link" aria-hidden="true">Смотреть</span>'
        if preview:
            attrs.append(f'data-preview="{escape(preview)}"')
            status += f' <button type="button" class="case-preview-button" aria-label="Превью: {escape(title)}">Превью</button>'
        category = re.sub(r'^Прочее\s*/\s*|\s*/\s*Прочее\b', '', item['categoryLabel']).strip()
        rows.append(f'''              <div {' '.join(attrs)}>
                <span class="cases-row__year">{escape(item['year'])}</span>
                <span class="cases-row__project">{project}</span>
                <span class="cases-row__category">{escape(category)}</span>
                <span class="cases-row__status">{status}</span>
              </div>''')
    return '\n'.join(rows)


def render(path, text):
    head = r'^      <div class="wrap-wide master-grid head-shell" data-mobile-menu>.*?(?=^      <div class="wrap-wide">|^    </header>)'
    text = re.sub(head, lambda match: shell(path, match[0]) + '\n', text, count=1, flags=re.M | re.S)
    attrs = r'^    <footer ((?:id="contacts" )?class="foot(?: foot--compact)?")>.*?^    </footer>'
    prefix = '../' * (len(path.parts) - 1) or './'
    text = re.sub(attrs, lambda match: FOOTER.replace('{{attributes}}', match[1]).replace('{{root}}', prefix), text, flags=re.M | re.S)
    if path == Path('cases/index.html'):
        text = re.sub(
            r'(<!-- generated:cases -->\n).*?(              <!-- /generated:cases -->)',
            lambda match: match[1] + case_rows() + '\n' + match[2], text, flags=re.S,
        )
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='fail if generated markup is out of sync')
    check = parser.parse_args().check
    pages = subprocess.check_output(['git', 'ls-files', '*.html'], cwd=ROOT, text=True).splitlines()
    stale = []
    for page in pages:
        path = ROOT / page
        old = path.read_text()
        new = render(Path(page), old)
        if old != new:
            stale.append(page)
            if not check:
                path.write_text(new)
    if stale and check:
        raise SystemExit('Run python3 scripts/render-site.py to update: ' + ', '.join(stale))


if __name__ == '__main__':
    main()
