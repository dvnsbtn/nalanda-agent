"""
Builds a static website from the notes folder.

Each lecture's PDF is rendered to page images, so the notes display in any
browser (including ones that can't show PDFs inline). Everything lives in one
index.html with #links per course and lecture, plus an img/ folder.

    python build_site.py            # site/ for local use, with PDF and .tex downloads
    python build_site.py --web      # site/ without the PDF and .tex files, for hosting
"""
import argparse
import json
import shutil
from html import escape, unescape

import pymupdf

from config import NOTES, SITE

DPI = 120


def load_courses():
    courses = []
    for course_dir in sorted(p for p in NOTES.iterdir() if p.is_dir()):
        info_file = course_dir / "course.json"
        info = json.loads(info_file.read_text()) if info_file.exists() else {}
        lectures = []
        for lec_dir in sorted(course_dir.glob("lecture-*")):
            if (lec_dir / "meta.json").exists() and (lec_dir / "notes.pdf").exists():
                lectures.append({**json.loads((lec_dir / "meta.json").read_text()), "dir": lec_dir})
        lectures.sort(key=lambda l: l["number"])
        if lectures:
            courses.append({
                "code": info.get("code", course_dir.name),
                "name": unescape(info.get("fullname", course_dir.name)),
                "slug": course_dir.name.lower(),
                "lectures": lectures,
            })
    return courses


def render_pages(pdf_path, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    names = []
    with pymupdf.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            name = f"p{i:02d}.png"
            page.get_pixmap(dpi=DPI).save(out_dir / name)
            names.append(name)
    return names


def build_site(web=False):
    if SITE.exists():
        shutil.rmtree(SITE)
    SITE.mkdir()
    courses = load_courses()

    course_cards, course_views, lecture_views = [], [], []
    for c in courses:
        cid = c["slug"]
        course_cards.append(
            f'<a class="card" href="#{cid}"><b>{escape(c["code"])}</b>'
            f'<span>{escape(c["name"])}</span><small>{len(c["lectures"])} lecture{"s" if len(c["lectures"]) != 1 else ""}</small></a>'
        )

        rows = []
        for i, l in enumerate(c["lectures"]):
            lid = f'{cid}-{l["dir"].name}'
            rows.append(f'<a class="row" href="#{lid}"><span class="n">{l["number"]:02d}</span>{escape(l["title"])}</a>')

            rel = f'img/{cid}/{l["dir"].name}'
            pages = render_pages(l["dir"] / "notes.pdf", SITE / rel)
            imgs = "".join(
                f'<img src="{rel}/{p}" alt="Page {n}" loading="lazy">' for n, p in enumerate(pages, start=1)
            )

            downloads = ""
            if not web:
                files = SITE / "files" / cid / l["dir"].name
                files.mkdir(parents=True)
                shutil.copy(l["dir"] / "notes.pdf", files / "notes.pdf")
                if (l["dir"] / "notes.tex").exists():
                    shutil.copy(l["dir"] / "notes.tex", files / "notes.tex")
                downloads = (f'<p class="dl"><a href="files/{cid}/{l["dir"].name}/notes.pdf">PDF</a>'
                             f'<a href="files/{cid}/{l["dir"].name}/notes.tex">LaTeX source</a></p>')

            prev_l = c["lectures"][i - 1] if i > 0 else None
            next_l = c["lectures"][i + 1] if i + 1 < len(c["lectures"]) else None
            nav = (f'<a href="#{cid}-{prev_l["dir"].name}">&larr; {escape(prev_l["title"])}</a>' if prev_l else "<span></span>") + \
                  (f'<a href="#{cid}-{next_l["dir"].name}">{escape(next_l["title"])} &rarr;</a>' if next_l else "")

            lecture_views.append(
                f'<section class="view" id="{lid}">'
                f'<nav class="crumbs"><a href="#">Courses</a> / <a href="#{cid}">{escape(c["code"])}</a></nav>'
                f'<h1>Lecture {l["number"]}: {escape(l["title"])}</h1>'
                f'<p class="muted">{escape(c["name"])} &middot; from {escape(l["source_file"])} &middot; {len(pages)} pages</p>'
                f'{downloads}<div class="pages">{imgs}</div><nav class="pager">{nav}</nav></section>'
            )

        course_views.append(
            f'<section class="view" id="{cid}">'
            f'<nav class="crumbs"><a href="#">Courses</a></nav>'
            f'<h1>{escape(c["code"])}</h1><p class="muted">{escape(c["name"])}</p>'
            f'<div class="list">{"".join(rows)}</div></section>'
        )

    home = (
        '<section class="view" id="home"><h1>Course notes</h1>'
        '<p class="muted">Lecture notes generated from the course slides, organised by course and lecture.</p>'
        f'<div class="grid">{"".join(course_cards) or "<p>No notes yet.</p>"}</div></section>'
    )

    (SITE / "index.html").write_text(PAGE.replace("{{BODY}}", home + "".join(course_views) + "".join(lecture_views)))
    print(f"Site built in {SITE} ({len(courses)} courses)")


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Course notes</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;600;800&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#0e1116);--ink:light-dark(#14171c,#e8eaee);--muted:light-dark(#5b6470,#9aa3ae);
--line:light-dark(#e3e6ea,#262b33);--accent:#0a5cff;--card:light-dark(#f6f8fa,#161a21)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Figtree,system-ui,sans-serif;overflow-x:clip}
main{max-width:1000px;margin:0 auto;padding:clamp(24px,4vw,56px) max(4vw,16px)}
h1{font-size:clamp(28px,4vw,40px);line-height:1.1;font-weight:800;margin:.2em 0 .25em;text-wrap:balance}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
a:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:4px}
.muted{color:var(--muted);margin:0 0 1.5rem}
.view{display:none}.view.on{display:block}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,280px),1fr));gap:14px}
.card{display:flex;flex-direction:column;gap:4px;padding:18px 20px;border-radius:12px;background:var(--card);
border-left:6px solid var(--accent);color:var(--ink)}
.card b{font-size:22px;font-weight:800}.card small{color:var(--muted)}.card:hover{text-decoration:none;background:var(--line)}
.list{border-top:1px solid var(--line)}
.row{display:flex;gap:16px;align-items:baseline;padding:14px 4px;border-bottom:1px solid var(--line);color:var(--ink);font-size:17px}
.row:hover{text-decoration:none;color:var(--accent)}
.n{font-weight:800;color:var(--accent);min-width:2.2em;font-variant-numeric:tabular-nums}
.crumbs{font-size:14px;color:var(--muted)}
.dl a{margin-right:18px;font-weight:600}
.pages{display:grid;gap:18px;margin-top:8px}
.pages img{width:100%;height:auto;display:block;background:#fff;border-radius:6px;box-shadow:0 1px 2px rgba(0,0,0,.08),0 6px 24px rgba(0,0,0,.08)}
.pager{display:flex;justify-content:space-between;gap:16px;margin-top:28px;flex-wrap:wrap;font-weight:600}
</style>
</head>
<body>
<main>
{{BODY}}
</main>
<script>
{
  const show = () => {
    const id = location.hash.slice(1) || "home";
    const target = document.getElementById(id) || document.getElementById("home");
    document.querySelectorAll(".view").forEach(v => v.classList.toggle("on", v === target));
    window.scrollTo(0, 0);
  };
  window.addEventListener("hashchange", show);
  show();
}
</script>
</body>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--web", action="store_true", help="leave out PDF and .tex files")
    build_site(web=parser.parse_args().web)
