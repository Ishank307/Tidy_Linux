"""Validated local catalog. Loading and searching never use a network."""
from dataclasses import dataclass
from importlib.resources import files
from urllib.parse import urlsplit
import json
import platform
import re

CATEGORIES = ('Editors & IDEs', 'Programming Languages', 'Developer Tools', 'API & Database Tools',
              'Containers & Virtualization', 'AI & Machine Learning', 'Productivity & Utilities')


def https_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError('Invalid source URL')
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.port not in (None, 443) or parsed.fragment or '\\' in value
            or any(ord(c) < 33 or ord(c) == 127 for c in value)):
        raise ValueError('HTTPS URLs without credentials/fragments are required')
    return value


@dataclass(frozen=True)
class Recipe:
    provider: str
    target: str
    source: str


@dataclass(frozen=True)
class App:
    app_id: str
    name: str
    description: str
    category: str
    keywords: tuple[str, ...]
    publisher: str
    website: str
    architectures: tuple[str, ...]
    recipes: tuple[Recipe, ...]
    note: str


def load_catalog(data=None):
    if data is None:
        data = json.loads(files(__package__).joinpath('apps.json').read_text())
    if not isinstance(data, list) or len(data) > 100:
        raise ValueError('Catalog must be a bounded list')
    apps, seen = [], set()
    for raw in data:
        fields = {'id','name','description','category','keywords','publisher','website','architectures','recipes','note'}
        if not isinstance(raw, dict) or set(raw) != fields:
            raise ValueError('Unexpected catalog fields')
        for key in ('id','name','description','category','publisher','website','note'):
            if not isinstance(raw[key], str) or len(raw[key]) > 1500 or any(ord(c) < 32 for c in raw[key]):
                raise ValueError('Invalid catalog text')
        if not re.fullmatch(r'[a-z][a-z0-9-]{1,60}', raw['id']) or raw['id'] in seen or raw['category'] not in CATEGORIES:
            raise ValueError('Duplicate ID or invalid ID/category')
        seen.add(raw['id'])
        https_url(raw['website'])
        if (not isinstance(raw['architectures'], list) or not raw['architectures']
                or not set(raw['architectures']) <= {'x86_64','aarch64','i686'}):
            raise ValueError('Invalid architectures')
        if not isinstance(raw['keywords'], list) or len(raw['keywords']) > 30 or any(not isinstance(k,str) or len(k)>100 for k in raw['keywords']):
            raise ValueError('Invalid keywords')
        if not isinstance(raw['recipes'], list) or len(raw['recipes']) > 3:
            raise ValueError('Invalid recipes')
        recipes = []
        for item in raw['recipes']:
            if not isinstance(item, dict) or set(item) != {'provider','target','source'}:
                raise ValueError('Invalid recipe')
            provider, target, source = item['provider'], item['target'], item['source']
            if not all(isinstance(x,str) for x in (provider,target,source)):
                raise ValueError('Invalid recipe values')
            https_url(source)
            if provider == 'dnf':
                if not re.fullmatch(r'[a-z0-9][a-z0-9+.-]{0,80}', target) or source != 'https://packages.fedoraproject.org/':
                    raise ValueError('Only Fedora package recipes are allowed')
            elif provider == 'flatpak':
                if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_-]*){2,}', target) or source != 'https://dl.flathub.org/repo/':
                    raise ValueError('Only exact Flathub IDs are supported')
            elif provider == 'github':
                if not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+', target) or source != 'https://github.com/' + target:
                    raise ValueError('Invalid GitHub repository recipe')
            else:
                raise ValueError('Unsupported provider; omit recipes for setup-only apps')
            recipe = Recipe(provider, target, source)
            if recipe in recipes:
                raise ValueError('Duplicate recipe')
            recipes.append(recipe)
        apps.append(App(raw['id'],raw['name'],raw['description'],raw['category'],tuple(raw['keywords']),raw['publisher'],raw['website'],
                        tuple(raw['architectures']),tuple(recipes),raw['note']))
    return tuple(apps)


def host_arch():
    value = platform.machine().lower()
    return {'amd64':'x86_64','arm64':'aarch64','i386':'i686'}.get(value, value)


def search(apps, query='', category=None):
    words = query.casefold().split()
    return tuple(app for app in apps if (category is None or app.category == category) and
                 all(word in ' '.join((app.name,app.description,app.category,*app.keywords)).casefold() for word in words))
