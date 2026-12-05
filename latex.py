"""Compiles LaTeX and reports errors in a form that is short enough to send back to the model."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def compile_tex(source: str, out_dir: Path | None = None) -> tuple[bool, str, Path | None]:
    """Returns (success, message, pdf_path). On failure the message holds the relevant log lines."""
    pdflatex = shutil.which("pdflatex")
    if not pdflatex:
        return False, "pdflatex is not installed on this machine.", None

    work = Path(tempfile.mkdtemp(prefix="notes_"))
    (work / "notes.tex").write_text(source, encoding="utf-8")

    # Run twice so the table of contents and references settle.
    for _ in range(2):
        try:
            result = subprocess.run(
                [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "notes.tex"],
                cwd=work, capture_output=True, text=True, errors="replace", timeout=180,
            )
        except subprocess.TimeoutExpired:
            return False, "pdflatex timed out (possible infinite loop in a macro or TikZ picture).", None
        if result.returncode != 0:
            return False, summarize_log(work / "notes.log", result.stdout), None

    pdf = work / "notes.pdf"
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf = Path(shutil.copy(pdf, out_dir / "notes.pdf"))
    warnings = count_warnings(work / "notes.log")
    return True, f"Compiled successfully. {warnings}", pdf


def summarize_log(log_path: Path, fallback: str) -> str:
    text = log_path.read_text(errors="replace") if log_path.exists() else fallback
    lines = text.splitlines()
    picked = []
    for i, line in enumerate(lines):
        if line.startswith("!"):
            # The error line plus a few lines of context, which include "l.<line number>"
            picked.extend(lines[i:i + 6])
    if not picked:
        picked = lines[-40:]
    return "LaTeX failed:\n" + "\n".join(picked[:60])


def count_warnings(log_path: Path) -> str:
    if not log_path.exists():
        return ""
    log = log_path.read_text(errors="replace")
    overfull = len(re.findall(r"Overfull \\hbox", log))
    undefined = len(re.findall(r"undefined", log, flags=re.I))
    if not (overfull or undefined):
        return "No warnings."
    return f"Warnings: {overfull} overfull boxes, {undefined} undefined references."
