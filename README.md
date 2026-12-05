# Nalanda notes agent

Turns lecture slides posted on Nalanda (BITS Pilani's Moodle) into LaTeX notes and publishes them as a small website, organised by course and lecture.

I built this to learn how LLM agents work in practice: tool calling, the agent loop, keeping state between runs, and using a second model to review the first one's work.

## What it does

1. Asks Nalanda which courses I'm enrolled in and which slide files each course has.
2. Skips anything it has already handled (tracked in a local SQLite database).
3. A **planner agent** looks at the new files and decides which are lecture slides, what order they go in, and what each lecture should be called. Assignments, quizzes and duplicates are skipped.
4. For each lecture, a **writer agent** reads the slides (PDF, including diagrams and equations) and writes LaTeX notes. It compiles them with `pdflatex`, reads any errors, fixes them and tries again until the document builds.
5. A **reviewer** compares the notes with the slides and lists missing topics or wrong formulas. If it finds serious problems, the writer revises once.
6. The website is rebuilt: courses → lectures → notes (embedded PDF plus the `.tex` source).

```
agent.py ─ planner loop
   ├── list_courses          → Moodle API
   ├── list_new_files        → Moodle API + state.db
   ├── skip_file             → state.db
   └── write_lecture_notes
          ├── download + convert to PDF
          ├── writer loop ── compile_latex → pdflatex
          ├── reviewer (structured JSON)
          └── save to notes/<course>/lecture-NN/
build_site.py → site/
```

## Project layout

| File | Purpose |
|---|---|
| `agent.py` | Entry point and the planner agent's tools |
| `llm.py` | The agent loop shared by both agents (Gemini API) |
| `writer.py` | Writer and reviewer prompts, the compile-and-fix loop |
| `nalanda.py` | Moodle web-service client (courses, files, downloads) |
| `slides.py` | Converts PPT/PPTX to PDF and shrinks very large decks |
| `latex.py` | Runs `pdflatex` and trims the log down to the useful error lines |
| `state.py` | SQLite table of handled files |
| `build_site.py` | Static site generator |

## Setup

Ubuntu, Python 3.10+.

```bash
sudo apt install texlive-latex-extra texlive-pictures libreoffice-impress
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in the values
```

- `NALANDA_TOKEN`: a Moodle mobile web-service token for your account.
- `GEMINI_API_KEY`: a Gemini API key from Google AI Studio.
- `MODEL` (optional): any Gemini model id; defaults to `gemini-3.8-flash`.

## Usage

```bash
python agent.py --dry-run          # list new files, no model calls
python agent.py --course 4821      # one course
python agent.py --max 5            # up to 5 lectures this run (default 3)
python build_site.py               # rebuild the site only
cd site && python -m http.server   # view at http://localhost:8000
```

## Running it automatically

`.github/workflows/update-notes.yml` runs the agent every afternoon on GitHub Actions:

1. installs LaTeX and the Python packages,
2. runs `agent.py` (1 new lecture by default, to stay inside Gemini's free daily quota),
3. commits the new notes and `state.db` back to the repo, so the next run knows what's done,
4. rebuilds the site and deploys it to GitHub Pages.

It needs two repository secrets, `NALANDA_TOKEN` and `GEMINI_API_KEY`, and Pages set to deploy from GitHub Actions. You can also start a run by hand from the Actions tab and choose a course or a lecture limit.

## Notes

- Each run logs how many model calls and tokens it used. Use `--max` to stay inside the free tier's limits.
- Tokens and keys live only in `.env` (git-ignored) or in GitHub secrets.
