# -*- coding: utf-8 -*-
"""Drive Illustrator via COM (pywin32) to execute an ExtendScript file.

Usage:  python run_ai_com.py <script.jsx> [output.ai]

Notes:
- pywin32 is the ONLY COM channel that survives restricted hosts.
  PowerShell `New-Object -ComObject` and cscript are blocked by policy.
- Coordinate systems: ExtendScript y grows UPWARD; browsers/SVG y grows
  DOWNWARD. All flips must happen in Python (see ai_kit.Transform).
- If Illustrator shows "cannot create new illustration", a document is
  open in the foreground; the emitted JSX auto-closes stale docs whose
  names start with the configured prefixes before creating a new one.
"""
import sys
import win32com.client

jsx_path = sys.argv[1]
with open(jsx_path, 'r', encoding='ascii') as f:
    jsx = f.read()

ai = win32com.client.Dispatch("Illustrator.Application")
print("Illustrator version:", ai.Version)
ai.DoJavaScript(jsx)
print("script done")
