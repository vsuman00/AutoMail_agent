"""Spreadsheet sync package (Phase 5; ARCH §18; D16/D17).

DB is authoritative. The sheet is an import source, human dashboard, and export
target for platform-owned columns only. Conflicts quarantine; a sheet Do-Not-Contact
flag suppresses before any future send. See `engine.py` for the worker logic.
"""
