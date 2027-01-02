"""R009-REVISE-01 read-only, offline audit helpers.

The modules in this package never import a model runtime, an OCR runner, a
scorer or any component that can start inference.  They consume only sealed
files and emit aggregate diagnostics.
"""

__all__ = []
