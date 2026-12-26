#!/usr/bin/env python3
"""Check dependencies for the academic-paper-highlighter skill.

Prints what is available and the install commands for anything missing.
Exit code 0 if the required packages are present, 1 otherwise.
"""
import importlib.util
import platform
import shutil
import subprocess
import sys

REQUIRED = {"pymupdf": "pymupdf", "docx": "python-docx"}
OCR_PY = {"pytesseract": "pytesseract", "pdf2image": "pdf2image"}
OCR_BIN = ["tesseract", "pdftoppm", "ocrmypdf"]


def has(mod):
    if mod == "pymupdf" and importlib.util.find_spec("pymupdf") is None:
        return importlib.util.find_spec("fitz") is not None
    return importlib.util.find_spec(mod) is not None


def main():
    print(f"Python: {sys.executable} ({platform.python_version()})")
    venv = sys.prefix != sys.base_prefix
    print(f"Virtual env active: {'yes' if venv else 'no'}")
    print(f"uv available: {'yes' if shutil.which('uv') else 'no'}\n")

    missing_req = [pkg for mod, pkg in REQUIRED.items() if not has(mod)]
    missing_ocr = [pkg for mod, pkg in OCR_PY.items() if not has(mod)]

    print("Required packages:")
    for mod, pkg in REQUIRED.items():
        print(f"  [{'ok' if has(mod) else 'MISSING'}] {pkg}")
    print("\nOCR packages (only for scanned PDFs):")
    for mod, pkg in OCR_PY.items():
        print(f"  [{'ok' if has(mod) else 'missing'}] {pkg}")
    print("\nSystem binaries (only for scanned PDFs):")
    for b in OCR_BIN:
        print(f"  [{'ok' if shutil.which(b) else 'missing'}] {b}")
    if shutil.which("tesseract"):
        try:
            langs = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout
            print(f"  tesseract 'spa' language pack: {'ok' if 'spa' in langs.split() else 'missing'}")
        except Exception:
            pass

    if missing_req or missing_ocr:
        pip = "uv pip install" if shutil.which("uv") and venv else f"{sys.executable} -m pip install"
        if not venv:
            pip += " --user"
        print("\nInstall commands:")
        if missing_req:
            print(f"  {pip} {' '.join(missing_req)}")
        if missing_ocr:
            print(f"  (OCR, optional) {pip} {' '.join(missing_ocr)}")
        if not venv:
            print("  If pip reports 'externally-managed-environment', create a venv instead:")
            print("    python3 -m venv ~/.claude/skills/academic-paper-highlighter/.venv")
            print("    ~/.claude/skills/academic-paper-highlighter/.venv/bin/pip install " + " ".join(missing_req))
    sysname = platform.system()
    if not shutil.which("tesseract") or not shutil.which("pdftoppm"):
        print("\nOCR system binaries (optional):")
        if sysname == "Linux":
            print("  sudo apt install tesseract-ocr tesseract-ocr-spa poppler-utils ocrmypdf")
        elif sysname == "Darwin":
            print("  brew install tesseract tesseract-lang poppler ocrmypdf")
        else:
            print("  Install Tesseract (UB Mannheim build) and Poppler for Windows, and add both to PATH.")

    sys.exit(1 if missing_req else 0)


if __name__ == "__main__":
    main()
