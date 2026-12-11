"""Refresh checked-in HTML fragments from templates and the portfolio data."""

import argparse
from html import escape
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'templates/header.html').read_text().rstrip()
FOOTER = (ROOT / 'templates/footer.html').read_text().rstrip()
ITEMS = json.loads((ROOT / 'templates/cases.json').read_text())
ENGLISH_TITLES = json.loads((ROOT / 'templates/case-titles-en.json').read_text())
RESEARCH_MIRRORS = {
    Path('en') / source.relative_to(ROOT): source.relative_to(ROOT)
    for source in (ROOT / 'research').rglob('index.html')
}
ENGLISH_CATEGORIES = {
    'Брендинг': 'Branding', 'Веб': 'Web', 'Навигация': 'Wayfinding',
    'Шрифты': 'Type design', 'Упаковка': 'Packaging', 'Прочее': 'Other',
    'Спецпроект': 'Special project', 'Брендбук': 'Brand guidelines',
    'Логотип': 'Logo', 'Логобук': 'Logo guidelines', 'Графика продукта': 'Product graphics',
    'Графика': 'Graphics',
}


def route(path):
    parent = path.parent.as_posix()
    return '/' if parent == '.' else f'/{parent}/'


def translations(path):
    english = path.parts[0] == 'en'
    russian = Path(*path.parts[1:]) if english else path
    alternate = Path('en') / russian
    return english, russian, alternate


def shell(path, previous):
    english, russian, alternate = translations(path)
    prefix = '../' * (len(path.parts) - 1) or './'
    home = russian == Path('index.html')
    section = russian.parts[0]
    if english:
        brand = '<div class="brand">cinazes</div>' if home else '<a class="brand" href="/en/">cinazes</a>'
        result = HEADER.replace('{{brand}}', brand).replace('{{root}}', '/')
        for original, localized in {
            'Основная навигация': 'Main navigation',
            'Вторичная навигация': 'Secondary navigation',
            'работы': 'work',
            'шрифты': 'type',
            'лаборатория': 'lab',
            'Типограф': 'text cleaner',
            'Исправление раскладки': 'keyboard layout fixer',
            'исследования': 'research<sup class="nav-locale" lang="en" aria-label="in Russian">RU</sup>',
            'журнал': 'journal<sup class="nav-locale" lang="en" aria-label="in Russian">RU</sup>',
            'обо мне': 'about',
            'связаться': 'contact',
            'москва': 'moscow',
            'меню': 'menu',
            'закрыть': 'close',
        }.items():
            result = result.replace(original, localized)
        for translated_section in ('cases', 'about', 'research'):
            result = result.replace(f'href="/{translated_section}/"', f'href="/en/{translated_section}/"')
        result = result.replace('href="/lab/typograph/"', 'href="/en/lab/typograph/"')
        result = result.replace('href="/lab/layout-fixer/"', 'href="/en/lab/layout-fixer/"')
        target = f'href="/en/{section}/"'
    else:
        brand = re.search(r'<(?:a|div) class="brand"[^>]*>чиназес</(?:a|div)>', previous)[0]
        result = HEADER.replace('{{brand}}', brand).replace('{{root}}', prefix)
        target = f'href="{prefix}{section}/"'
    if not home:
        if section in {'about', 'cases', 'research'}:
            current = ' aria-current="page"' if len(russian.parts) == 2 else ''
            result = result.replace(target, f'class="nav-active"{current} {target}')
        if 'nav-trigger nav-active' in previous:
            result = result.replace('class="nav-trigger"', 'class="nav-trigger nav-active"')
    other_route = route(russian) if english else '/en/'
    if not english and (alternate in RESEARCH_MIRRORS or (ROOT / alternate).is_file()):
        other_route = route(alternate)
    lang, name = ('ru', 'Русская версия') if english else ('en', 'English version')
    switch = (
        f'<a class="language-switch" href="{other_route}" lang="{lang}" hreflang="{lang}" aria-label="{name}">'
        f'<span class="language-switch__label">{lang}</span></a>'
    )
    return result.replace('{{language_switch}}', switch)


def case_rows(english=False):
    rows = []
    for i, item in enumerate(ITEMS):
        previous = ITEMS[i - 1] if i else {}
        following = ITEMS[i + 1] if i + 1 < len(ITEMS) else {}
        title = item['title']
        archived = item['status'] == 'Архив'
        href = item['href']
        viewable = item['status'] == 'Смотреть ↗' and bool(href and href != '#')
        preview = item.get('preview') if not viewable else None
        display_title = ENGLISH_TITLES.get(title, title) if english else title
        categories = item['category']
        if english:
            categories = [ENGLISH_CATEGORIES[category] for category in categories]
            if href.startswith('./'):
                slug = href[2:]
                href = f'/en/cases/{slug}' if (ROOT / 'en/cases' / slug / 'index.html').is_file() else f'/cases/{slug}'
            if preview:
                preview = '/' + preview.removeprefix('../')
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
            f'data-category="{escape(",".join(categories))}"',
            f'data-archive="{str(archived).lower()}"',
        ]
        if archived:
            attrs.append('hidden')
        project = escape(display_title)
        statuses = {'Архив': 'Archive', 'Скоро': 'Coming soon'}
        status = escape(statuses.get(item['status'], item['status']) if english else item['status'])
        view_label = 'View' if english else 'Смотреть'
        preview_label = 'Preview' if english else 'Превью'
        if viewable:
            external = ' target="_blank" rel="noopener noreferrer"' if href.startswith('http') else ''
            project = f'<a class="cases-row__project-link" href="{escape(href)}"{external}>{project}</a>'
            status = f'<span class="cases-row__status-link" aria-hidden="true">{view_label}</span>'
        if preview:
            attrs.append(f'data-preview="{escape(preview)}"')
            status += f' <button type="button" class="case-preview-button" aria-label="{preview_label}: {project}">{preview_label}</button>'
        category = re.sub(r'^Прочее\s*/\s*|\s*/\s*Прочее\b', '', item['categoryLabel']).strip()
        if english:
            category = ' / '.join(ENGLISH_CATEGORIES.get(part, part) for part in category.split(' / '))
        rows.append(f'''              <div {' '.join(attrs)}>
                <span class="cases-row__year">{escape(item['year'])}</span>
                <span class="cases-row__project">{project}</span>
                <span class="cases-row__category">{escape(category)}</span>
                <span class="cases-row__status">{status}</span>
              </div>''')
    return '\n'.join(rows)


def research_mirror(source, text):
    def localize_link(match):
        attr, href = match.groups()
        url = urlsplit(href)
        if url.scheme or url.netloc or not url.path:
            return match[0]
        target = urljoin(route(source), href)
        if urlsplit(target).path.startswith('/research/'):
            target = '/en' + target
        return f'{attr}="{target}"'

    text = re.sub(r'(?<![\w-])(href|src|data-lightbox-src)="([^"]+)"', localize_link, text)
    is_archive = source == Path('research/index.html')
    text = text.replace('<html lang="ru">', '<html lang="en">', 1)
    if is_archive:
        replacements = {
            '<title>Исследования — CINAZES</title>': '<title>Research — CINAZES</title>',
            'content="Исследования — CINAZES"': 'content="Research — CINAZES"',
            'content="Переводы классических и современных текстов о типографике."':
                'content="Translations of classic and contemporary texts on typography."',
            'https://cinazes.ru/research/': 'https://cinazes.ru/en/research/',
            '<h1 id="research-title">Исследования.</h1>': '<h1 id="research-title">Research.</h1>',
            'Переводы классических и современных текстов о типографике.':
                'Translations of classic and contemporary texts on typography.',
            '<span>Год</span>': '<span>Year</span>',
            '<span>Публикация</span>': '<span>Publication</span>',
            '<span>Тема</span>': '<span>Theme</span>',
            '<span>Формат</span>': '<span>Format</span>',
            'Ментальная концепция': 'Mental concept',
            '>перевод</span>': '>translation</span>',
        }
        for original, translated in replacements.items():
            text = text.replace(original, translated)
        text = text.replace('<main ', '<main lang="en" ', 1)
    else:
        text = text.replace('<title>', '<title lang="ru">', 1)
        text = text.replace('<main ', '<main lang="ru" ', 1)
    text = text.replace('<div class="research-lightbox"', '<div lang="ru" class="research-lightbox"', 1)
    return text.replace('>Перейти к содержанию</a>', '>Skip to content</a>', 1)


def render(path, text):
    head = r'^      <div class="wrap-wide master-grid head-shell" data-mobile-menu>.*?(?=^      <div class="wrap-wide">|^    </header>)'
    text = re.sub(head, lambda match: shell(path, match[0]) + '\n', text, count=1, flags=re.M | re.S)
    attrs = r'^    <footer ((?:id="contacts" )?class="foot(?: foot--compact)?")>.*?^    </footer>'
    prefix = '../' * (len(path.parts) - 1) or './'
    text = re.sub(attrs, lambda match: FOOTER.replace('{{attributes}}', match[1]).replace('{{root}}', prefix), text, flags=re.M | re.S)
    english, russian, alternate = translations(path)
    if english:
        text = text.replace('©чиназес. все права защищены', '© CINAZES. All rights reserved')
        text = re.sub(r'href="[^"]*privacy/">политика', 'href="/en/privacy/">privacy', text)
    if alternate not in RESEARCH_MIRRORS and (ROOT / alternate).is_file():
        tags = ''.join(
            f'    <link rel="alternate" hreflang="{lang}" href="https://cinazes.ru{route(variant)}" />\n'
            for lang, variant in [('ru', russian), ('en', alternate)]
        )
        text = re.sub(r'^    <link rel="alternate" hreflang="(?:en|ru)"[^>]*>\n', '', text, flags=re.M)
        text = text.replace('  </head>', tags + '  </head>', 1)
    if russian == Path('cases/index.html'):
        text = re.sub(
            r'(<!-- generated:cases -->\n).*?(              <!-- /generated:cases -->)',
            lambda match: match[1] + case_rows(english) + '\n' + match[2], text, flags=re.S,
        )
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='fail if generated markup is out of sync')
    check = parser.parse_args().check
    pages = subprocess.check_output(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '*.html'], cwd=ROOT, text=True).splitlines()
    stale = []
    for page in sorted(set(map(Path, pages)) | RESEARCH_MIRRORS.keys()):
        if page.parts[0] == 'templates':
            continue
        path = ROOT / page
        old = path.read_text() if path.is_file() else ''
        source = RESEARCH_MIRRORS.get(page)
        text = research_mirror(source, (ROOT / source).read_text()) if source else old
        new = render(page, text)
        if old != new:
            stale.append(page.as_posix())
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(new)
    if stale and check:
        raise SystemExit('Run python3 scripts/render-site.py to update: ' + ', '.join(stale))


if __name__ == '__main__':
    main()
