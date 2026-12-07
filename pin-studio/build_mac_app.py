#!/usr/bin/env python3
"""Refresh the runtime bundled with the Finder app before copying/installing it."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parent
runtime = root / 'Pin Studio.app' / 'Contents' / 'Resources' / 'runtime'
runtime.mkdir(parents=True, exist_ok=True)
if sys.platform=='darwin':subprocess.run(['/usr/bin/xcrun','swiftc','-module-cache-path',str(Path(tempfile.gettempdir())/'pin-studio-ocr-build'),'-O',str(root/'pin_ocr.swift'),'-o',str(root/'pin_ocr')],check=True)
for name in ('server.py', 'pin_import_auto.py', 'pin_ocr.swift', 'pin_ocr', 'auto_reschedule.py', 'template_photos.py', 'editorial_templates.py', 'template_library.py',
             'reference_render.py', 'reference_food.py', 'reference_travel.py', 'reference_prague.py', 'rich_text.py',
             'launch.py', 'requirements.txt'):
    shutil.copy2(root / name, runtime / name)
shutil.copytree(root / 'static', runtime / 'static', dirs_exist_ok=True)
print('Pin Studio.app is ready to copy to Applications.')
