"""Talks to Nalanda (Moodle) through its web-service API."""
import re
from html import unescape

import requests
from config import NALANDA_URL, NALANDA_TOKEN, DOWNLOADS

API = f"{NALANDA_URL}/webservice/rest/server.php"

# File types we know how to turn into notes
SLIDE_EXTENSIONS = (".pdf", ".ppt", ".pptx")


class NalandaError(Exception):
    pass


def call(function_name, **params):
    """Run one Moodle API function and return its JSON reply."""
    if not NALANDA_TOKEN:
        raise NalandaError("NALANDA_TOKEN is missing from .env")
    response = requests.post(API, data={
        "wstoken": NALANDA_TOKEN,
        "wsfunction": function_name,
        "moodlewsrestformat": "json",
        **params,
    }, timeout=60)
    response.raise_for_status()
    data = response.json()
    # Moodle reports errors inside a normal reply, so check for them
    if isinstance(data, dict) and "exception" in data:
        raise NalandaError(f"{data.get('errorcode')}: {data.get('message')}")
    return data


def get_me():
    return call("core_webservice_get_site_info")


def list_courses():
    me = get_me()
    courses = call("core_enrol_get_users_courses", userid=me["userid"])
    return [
        {"id": c["id"], "shortname": c.get("shortname", ""), "fullname": unescape(c.get("fullname", ""))}
        for c in courses
    ]


def list_slide_files(course_id):
    """Every PDF/PPT file in a course, with the section and item it sits in."""
    sections = call("core_course_get_contents", courseid=course_id)
    files = []
    for section in sections:
        for module in section.get("modules", []):
            for item in module.get("contents", []) or []:
                if item.get("type") != "file":
                    continue
                name = item.get("filename", "")
                if not name.lower().endswith(SLIDE_EXTENSIONS):
                    continue
                files.append({
                    "file_key": f"{course_id}:{module['id']}:{name}",
                    "section": section.get("name", ""),
                    "item_title": module.get("name", ""),
                    "filename": name,
                    "size_mb": round(item.get("filesize", 0) / 1e6, 1),
                    "uploaded": item.get("timemodified") or item.get("timecreated"),
                    "fileurl": item.get("fileurl", ""),
                })
    return files


def download(file_info):
    """Download one file and return where it was saved."""
    url = file_info["fileurl"]
    joiner = "&" if "?" in url else "?"
    safe_name = re.sub(r"[^\w.\-]+", "_", file_info["filename"])
    course_id = file_info["file_key"].split(":")[0]
    target = DOWNLOADS / course_id / safe_name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size > 0:
        return target
    with requests.get(f"{url}{joiner}token={NALANDA_TOKEN}", stream=True, timeout=300) as r:
        r.raise_for_status()
        if "application/json" in r.headers.get("Content-Type", ""):
            raise NalandaError(f"Download refused: {r.text[:200]}")
        with open(target, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
    return target
