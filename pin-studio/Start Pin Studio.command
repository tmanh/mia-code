#!/bin/zsh
cd "${0:A:h}"
if ! python3 -c 'from PIL import Image' 2>/dev/null; then
  echo 'Pillow is required. Install it with: python3 -m pip install --user Pillow'
  read '?Press Enter to close.'
  exit 1
fi
(sleep 2; open http://localhost:8765) &
python3 server.py
