"""
Turns one slide deck into compiled LaTeX notes.

Two agents work on each lecture:
  - the writer reads the slides, writes LaTeX, and keeps compiling until it builds;
  - the reviewer compares the finished notes with the slides and lists problems.
If the reviewer finds serious problems, the writer gets one chance to fix them.
"""
import json
from pathlib import Path

from latex import compile_tex
from llm import run_agent, ask_json, upload_pdf, user

WRITER_PROMPT = """You turn university lecture slides into clear study notes written in LaTeX.

Write notes a student could revise from without opening the slides:
- Follow the order of the lecture. Use \\section and \\subsection for its topics.
- Explain each idea in full sentences. Slides are terse; the notes should not be.
- Reproduce every definition, theorem, formula and derivation on the slides, with correct notation. Number important equations.
- Turn diagrams into a short description, a table, or a simple TikZ figure when that is genuinely clearer. Do not invent content that is not supported by the slides.
- Add a short "Key takeaways" list at the end.

Technical rules:
- A complete document: \\documentclass[11pt]{article} through \\end{document}.
- Only use packages from a standard TeX Live install (amsmath, amssymb, amsthm, geometry, hyperref, booktabs, enumitem, xcolor, tikz, pgfplots, listings, siunitx and similar).
- Do not include external image files; they do not exist.
- Write pure LaTeX. No Markdown syntax such as --- separators, **bold** or # headings.

Use the compile_latex tool to build your notes. If it reports errors, fix them and compile again. When it compiles, reply with one sentence saying you are done."""

REVIEWER_PROMPT = """You check study notes against the lecture slides they were written from.
Look for: topics on the slides that the notes leave out, wrong formulas or notation, statements the slides do not support, and parts that are confusing.
Only report real problems. Minor style preferences are not problems."""

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["good", "needs_changes"]},
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": ["major", "minor"]},
                    "problem": {"type": "string"},
                    "fix": {"type": "string"},
                },
                "required": ["severity", "problem", "fix"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["verdict", "issues"],
    "additionalProperties": False,
}

COMPILE_TOOL = {
    "name": "compile_latex",
    "description": (
        "Compiles a complete LaTeX document with pdflatex. Returns 'Compiled successfully' "
        "or the error lines from the log. Always send the whole document, not a fragment."
    ),
    "parameters": {
        "type": "object",
        "properties": {"tex": {"type": "string", "description": "The full LaTeX source"}},
        "required": ["tex"],
    },
}


def write_notes(pdf_path: Path, course_name: str, lecture_title: str, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    best = {"tex": None}

    def compile_latex(tex):
        ok, message, _ = compile_tex(tex, out_dir)
        if ok:
            best["tex"] = tex
        return message

    slides = upload_pdf(pdf_path)
    messages = [user(slides, f"Course: {course_name}\nLecture: {lecture_title}\n\nWrite the notes for these slides.")]
    handlers = {"compile_latex": compile_latex}

    run_agent(WRITER_PROMPT, messages, [COMPILE_TOOL], handlers)
    if best["tex"] is None:
        messages.append(user("The notes have not compiled yet. Keep fixing them until compile_latex succeeds."))
        run_agent(WRITER_PROMPT, messages, [COMPILE_TOOL], handlers)
    if best["tex"] is None:
        raise RuntimeError("The writer could not produce notes that compile")

    review = ask_json(REVIEWER_PROMPT, [
        slides,
        f"Notes (LaTeX source):\n\n{best['tex']}\n\nReview these notes against the slides.",
    ], REVIEW_SCHEMA)

    major = [i for i in review["issues"] if i["severity"] == "major"]
    if major:
        feedback = "\n".join(f"- {i['problem']} Fix: {i['fix']}" for i in major)
        messages.append(user(
            f"A reviewer compared your notes with the slides and found these problems:\n{feedback}\n\n"
            "Fix them, compile again, and reply when done."
        ))
        run_agent(WRITER_PROMPT, messages, [COMPILE_TOOL], handlers)

    (out_dir / "notes.tex").write_text(best["tex"], encoding="utf-8")
    (out_dir / "review.json").write_text(json.dumps(review, indent=2), encoding="utf-8")
    return {"major_issues": len(major), "minor_issues": len(review["issues"]) - len(major), "revised": bool(major)}
