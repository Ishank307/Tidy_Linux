#!/usr/bin/env python3
"""Offline validation of shipped catalog resources, not live package availability."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tidylinux.catalog import load_catalog
apps=load_catalog()
print(f'Validated {len(apps)} local entries; {sum(bool(a.recipes) for a in apps)} apps with typed recipes, {sum(not a.recipes for a in apps)} setup-only.')
