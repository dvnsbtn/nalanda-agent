"""
Entry point. Finds new slides on Nalanda and turns them into notes.

    python agent.py                 # process new lectures in every course
    python agent.py --course 4821   # only one course
    python agent.py --dry-run       # show what is new, without calling the model
"""
import argparse
import json
import logging
import re
from datetime import datetime

import nalanda
import slides
import state
from build_site import build_site
from config import ROOT, NOTES, LOGS, MAX_LECTURES_PER_RUN, MODEL
from llm import run_agent, usage, user
from writer import write_notes

log = logging.getLogger("agent")

PLANNER_PROMPT = """You manage a set of lecture notes built from course slides on the university's Moodle site.

Your job in this run: find slide files that have not been handled yet and decide what to do with each.
- Lecture slides: call write_lecture_notes. Give each lecture a number that fits the course's teaching order
  (use the section names, file names and upload dates, and continue from the lectures that already exist)
  and a short descriptive title, e.g. "Pipelining and Hazards" rather than "L7_final_v2".
  If the file name carries a lecture number (lec-12, L7, Lecture 3), use that number.
- Anything that is not lecture material (assignments, quizzes, question papers, handouts with only admin
  information, duplicates of a lecture already done): call skip_file with a short reason.
- Work through courses in the order given. Handle older lectures before newer ones.
- write_lecture_notes may refuse once this run's limit is reached. When that happens, stop and summarise.

When nothing is left to do, reply with a short summary of what you did."""

TOOLS = [
    {
        "name": "list_courses",
        "description": "Lists the courses the student is enrolled in, with their ids.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "list_new_files",
        "description": (
            "Lists slide files in a course that have not been processed or skipped yet, "
            "plus the lectures already written for that course."
        ),
        "parameters": {
            "type": "object",
            "properties": {"course_id": {"type": "integer"}},
            "required": ["course_id"],
        },
    },
    {
        "name": "write_lecture_notes",
        "description": (
            "Downloads one slide file and turns it into compiled LaTeX notes. Takes a few minutes. "
            "Returns a short report, or an error."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "file_key": {"type": "string"},
                "lecture_no": {"type": "integer"},
                "lecture_title": {"type": "string"},
            },
            "required": ["file_key", "lecture_no", "lecture_title"],
        },
    },
    {
        "name": "skip_file",
        "description": "Marks a file as not lecture material so it is not offered again.",
        "parameters": {
            "type": "object",
            "properties": {"file_key": {"type": "string"}, "reason": {"type": "string"}},
            "required": ["file_key", "reason"],
        },
    },
]


def course_code(fullname, course_id):
    """'11661002439_CS F317_AUG_2026' -> 'CS-F317'"""
    match = re.search(r"(?<![A-Za-z])([A-Z]{2,6})\s?([A-Z]\d{3})(?!\d)", fullname)
    return f"{match.group(1)}-{match.group(2)}" if match else f"course-{course_id}"


class Run:
    def __init__(self, db, only_course=None, limit=MAX_LECTURES_PER_RUN):
        self.db = db
        self.only_course = only_course
        self.limit = limit
        self.written = 0
        self.courses = {}
        self.files = {}

    def list_courses(self):
        courses = nalanda.list_courses()
        if self.only_course:
            courses = [c for c in courses if c["id"] == self.only_course]
        for c in courses:
            c["code"] = course_code(c["fullname"], c["id"])
            self.courses[c["id"]] = c
            state.save_course(self.db, c)
        return [{"id": c["id"], "code": c["code"], "name": c["fullname"]} for c in courses]

    def list_new_files(self, course_id):
        if course_id not in self.courses:
            return "Unknown course id. Call list_courses first."
        done = state.handled_keys(self.db, course_id)
        new = [f for f in nalanda.list_slide_files(course_id) if f["file_key"] not in done]
        for f in new:
            self.files[f["file_key"]] = f
        return {
            "existing_lectures": state.lectures(self.db, course_id),
            "new_files": [
                {
                    "file_key": f["file_key"],
                    "section": f["section"],
                    "item_title": f["item_title"],
                    "filename": f["filename"],
                    "size_mb": f["size_mb"],
                    "uploaded": datetime.fromtimestamp(f["uploaded"]).date().isoformat() if f["uploaded"] else None,
                }
                for f in new
            ],
        }

    def write_lecture_notes(self, file_key, lecture_no, lecture_title):
        if self.written >= self.limit:
            return f"Limit of {self.limit} lectures per run reached. Stop here; the rest will be done next run."
        info = self.files.get(file_key)
        if not info:
            return "Unknown file_key. Call list_new_files for its course first."
        course = self.courses[int(file_key.split(":")[0])]

        path = nalanda.download(info)
        pdf, pages = slides.prepare(path)
        out_dir = NOTES / course["code"] / f"lecture-{lecture_no:02d}"
        log.info("writing %s lecture %d (%d pages)", course["code"], lecture_no, pages)

        report = write_notes(pdf, course["fullname"], lecture_title, out_dir)

        meta = {
            "number": lecture_no,
            "title": lecture_title,
            "source_file": info["filename"],
            "section": info["section"],
            "pages": pages,
            "created": datetime.now().isoformat(timespec="minutes"),
            **report,
        }
        (out_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        (out_dir.parent / "course.json").write_text(json.dumps(course, indent=2), encoding="utf-8")
        state.mark_done(self.db, file_key, course["id"], lecture_no, lecture_title, out_dir.relative_to(ROOT))
        self.written += 1
        return {"saved_to": str(out_dir), **report}

    def skip_file(self, file_key, reason):
        state.mark_skipped(self.db, file_key, int(file_key.split(":")[0]), reason)
        return "Skipped."

    def handlers(self):
        return {t["name"]: getattr(self, t["name"]) for t in TOOLS}


def dry_run(only_course):
    db = state.connect()
    run = Run(db, only_course)
    for course in run.list_courses():
        result = run.list_new_files(course["id"])
        print(f"\n{course['code']}  {course['name']}  (id {course['id']})")
        print(f"  already written: {len(result['existing_lectures'])}")
        for f in result["new_files"]:
            print(f"  new: [{f['section']}] {f['filename']}  {f['size_mb']} MB")


def main():
    parser = argparse.ArgumentParser(description="Turn Nalanda slides into LaTeX notes.")
    parser.add_argument("--course", type=int, help="only this course id")
    parser.add_argument("--max", type=int, default=MAX_LECTURES_PER_RUN, help="lectures to write this run")
    parser.add_argument("--dry-run", action="store_true", help="list new files and stop")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logfile = LOGS / f"{datetime.now():%Y-%m-%d_%H%M}.log"
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.StreamHandler(), logging.FileHandler(logfile)],
    )
    for noisy in ("httpx", "httpcore", "anthropic", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    try:
        me = nalanda.get_me()
    except nalanda.NalandaError as e:
        raise SystemExit(f"Can't connect to Nalanda ({e}). Check NALANDA_TOKEN in .env.")
    log.info("connected to Nalanda as %s", me.get("fullname"))

    if args.dry_run:
        dry_run(args.course)
        return

    db = state.connect()
    run = Run(db, args.course, args.max)
    goal = "Process new slides for my courses."
    if args.course:
        goal = f"Process new slides for course {args.course} only."
    messages = [user(goal)]

    log.info("starting run with %s, limit %d lectures", MODEL, args.max)
    failed = False
    try:
        summary = run_agent(PLANNER_PROMPT, messages, TOOLS, run.handlers(), max_turns=60)
        print("\n" + summary)
    except Exception as e:
        # Lectures finished before the error are already saved, so keep them and publish.
        log.error("run stopped early: %s", e)
        failed = True

    build_site()
    log.info("site rebuilt. Lectures written: %d. Model calls: %d, tokens in/out: %d/%d",
             run.written, usage["calls"], usage["input"], usage["output"])
    if failed and not run.written:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
