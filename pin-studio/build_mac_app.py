#!/usr/bin/env python3
"""Refresh the runtime bundled with the Finder app before copying/installing it."""
from pathlib import Path
import shutil

root = Path(__file__).resolve().parent
runtime = root / 'Pin Studio.app' / 'Contents' / 'Resources' / 'runtime'
runtime.mkdir(parents=True, exist_ok=True)
for name in ('server.py', 'web_access.py', 'template_photos.py', 'editorial_templates.py', 'launch.py', 'requirements.txt'):
    shutil.copy2(root / name, runtime / name)
shutil.copytree(root / 'static', runtime / 'static', dirs_exist_ok=True)
print('Pin Studio.app is ready to copy to Applications.')
