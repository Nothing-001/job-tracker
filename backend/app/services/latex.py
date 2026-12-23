"""Compile LaTeX resumes to PDF with whatever engine is installed (Tectonic, XeLaTeX or pdfLaTeX).

Shell escape stays off, and compiling is limited to the installation owner (LaTeX can read local files).
"""

import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..config import get_settings
from ..errors import Invalid


class LatexError(Invalid):
    pass


def find_compiler() -> list[str] | None:
    configured = (get_settings().latex_compiler or "").strip()
    if configured:
        cmd = shlex.split(configured, posix=False)
        return cmd if shutil.which(cmd[0]) else None
    if shutil.which("tectonic"):
        return ["tectonic", "--keep-logs"]
    for engine in ("xelatex", "pdflatex", "lualatex"):
        if shutil.which(engine):
            return [engine, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape"]
    return None


def is_latex(text: str | None) -> bool:
    return bool(text) and ("\\documentclass" in (text or "") or "\\begin{document}" in (text or ""))


def compile_pdf(source: str, timeout: int = 180) -> bytes:
    cmd = find_compiler()
    if not cmd:
        raise LatexError(
            "No LaTeX compiler found. Install Tectonic or MiKTeX (or set LATEX_COMPILER), or compile in Overleaf and "
            "upload the PDF instead."
        )
    with tempfile.TemporaryDirectory(prefix="jobtracker-tex-", ignore_cleanup_errors=True) as tmp:
        tex = Path(tmp) / "resume.tex"
        tex.write_text(source, encoding="utf-8")
        exe = shutil.which(cmd[0]) or cmd[0]
        runs = 1 if "tectonic" in Path(exe).name.lower() else 2  # classic engines need a second pass for refs
        for _ in range(runs):
            try:
                proc = subprocess.run(
                    [exe, *cmd[1:], tex.name], cwd=tmp, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=timeout, check=False,
                )
            except subprocess.TimeoutExpired:
                raise LatexError(f"LaTeX took longer than {timeout}s.") from None
            if proc.returncode != 0:
                tail = "\n".join((proc.stdout + "\n" + proc.stderr).strip().splitlines()[-15:])
                raise LatexError(f"LaTeX failed:\n{tail}")
        pdf = Path(tmp) / "resume.pdf"
        if not pdf.exists():
            raise LatexError("The compiler finished but produced no PDF.")
        return pdf.read_bytes()
