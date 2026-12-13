"""Living Personal Profile & Monthly/Yearly Interests Timeline for Homebase."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import repo_context

if TYPE_CHECKING:
    from .storage import WorkspaceStorage

PROFILE_DIR = "profile"
INTERESTS_SUBDIR = "interests"
MONTH_KEY_RE = re.compile(r"^(\d{4})-(\d{2})")
YEAR_KEY_RE = re.compile(r"^\d{4}$")


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _atomic_write_text(path: Path, content: str) -> None:
    _atomic_write_bytes(path, content.encode("utf-8"))


def _atomic_write_json(path: Path, payload: dict) -> None:
    raw = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    _atomic_write_bytes(path, raw.encode("utf-8"))


def _read_json(path: Path, default: dict | None = None) -> dict | None:
    if not path.is_file():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else default
    except (OSError, ValueError):
        return default


def _extract_month_key(ts_or_date: int | float | str | None) -> str | None:
    """Parse a date string or epoch ms/s timestamp into YYYY-MM."""
    if ts_or_date is None or ts_or_date == "":
        return None
    if isinstance(ts_or_date, (int, float)):
        val = float(ts_or_date)
        if val <= 0:
            return None
        if val > 1e11:
            val /= 1000.0
        try:
            return datetime.fromtimestamp(val).strftime("%Y-%m")
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(ts_or_date, str):
        m = MONTH_KEY_RE.match(ts_or_date.strip())
        if not m:
            return None
        year, month = int(m.group(1)), int(m.group(2))
        if 1 <= month <= 12:
            return f"{year:04d}-{month:02d}"
    return None


def _normalize_topic(raw: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(raw or "").strip()).lstrip("#").strip()
    if len(cleaned) < 2:
        return ""
    return cleaned


def _extract_topics_from_knowledge(item: dict) -> list[str]:
    topics: list[str] = []
    for field in ("tags", "interestSignals"):
        raw_list = item.get(field)
        if isinstance(raw_list, list):
            for entry in raw_list:
                norm = _normalize_topic(str(entry))
                if norm:
                    topics.append(norm)
    return topics


def _extract_topics_from_digest(digest: dict) -> list[str]:
    topics: list[str] = []
    for field in ("interestSignals", "topics"):
        raw_list = digest.get(field)
        if isinstance(raw_list, list):
            for entry in raw_list:
                norm = _normalize_topic(str(entry))
                if norm:
                    topics.append(norm)
    return topics


def _scope_slug(scope: str | None) -> str:
    sc = str(scope or "general")
    if sc.startswith("project:"):
        return sc[len("project:") :]
    return ""


def _collect_workspace_snapshot(storage: WorkspaceStorage) -> dict:
    """Collect visible workspace records without scratch/ or raw meeting transcripts."""
    projects = storage.list_projects(include_hidden=False)
    project_map = {p["slug"]: p for p in projects}
    notes = storage.list_notes(scope="all", include_hidden=False)
    meetings = storage.list_meetings(scope="all", limit=500, offset=0).get("items", [])
    knowledge = storage.list_knowledge(scope="all", include_hidden=False)
    digests = storage.list_knowledge_digests()[:120]
    for proj in projects:
        pdir = storage.projects_root / proj["slug"]
        ctx = repo_context.load_repo_context(pdir)
        if ctx:
            proj["repoContext"] = ctx
    return {
        "projects": projects,
        "projectMap": project_map,
        "notes": notes,
        "meetings": meetings,
        "knowledge": knowledge,
        "digests": digests,
    }


def _classify_topic_kind(general_count: int, project_count: int) -> str:
    if general_count > 0 and project_count == 0:
        return "general_emerging"
    if project_count > 0 and general_count == 0:
        return "project_active"
    return "mixed"


def build_monthly_interest(
    snapshot: dict,
    year_month: str,
    *,
    now: datetime | None = None,
) -> dict:
    """Build a monthly interest and activity snapshot for YYYY-MM."""
    ts = now or datetime.now()
    project_map: dict[str, dict] = snapshot["projectMap"]

    notes = [
        n
        for n in snapshot["notes"]
        if _extract_month_key(n.get("updatedAt") or n.get("createdAt")) == year_month
    ]
    meetings = [
        m
        for m in snapshot["meetings"]
        if _extract_month_key(m.get("date") or m.get("createdAt")) == year_month
    ]
    knowledge = [
        k
        for k in snapshot["knowledge"]
        if _extract_month_key(k.get("date") or k.get("createdAt")) == year_month
    ]
    digests = [
        d for d in snapshot["digests"] if _extract_month_key(d.get("date")) == year_month
    ]

    gen_counts = {"notes": 0, "meetings": 0, "knowledge": 0}
    proj_counts: dict[str, dict] = {}

    def _bump_scope(scope: str | None, field: str) -> str:
        slug = _scope_slug(scope)
        if not slug:
            gen_counts[field] += 1
            return ""
        if slug not in proj_counts:
            proj_meta = project_map.get(slug, {})
            proj_counts[slug] = {
                "name": str(proj_meta.get("name") or slug),
                "notes": 0,
                "meetings": 0,
                "knowledge": 0,
            }
        proj_counts[slug][field] += 1
        return slug

    topic_acc: dict[str, dict] = {}

    def _add_topic(raw: str, *, slug: str = "") -> None:
        norm = _normalize_topic(raw)
        if not norm:
            return
        key = norm.lower()
        entry = topic_acc.get(key)
        if not entry:
            entry = {
                "topic": norm,
                "count": 0,
                "generalCount": 0,
                "projectCount": 0,
                "projects": set(),
            }
            topic_acc[key] = entry
        entry["count"] += 1
        if slug:
            entry["projectCount"] += 1
            entry["projects"].add(slug)
        else:
            entry["generalCount"] += 1

    for n in notes:
        _bump_scope(n.get("scope"), "notes")

    for m in meetings:
        _bump_scope(m.get("scope"), "meetings")

    for k in knowledge:
        slug = _bump_scope(k.get("scope"), "knowledge")
        for topic in _extract_topics_from_knowledge(k):
            _add_topic(topic, slug=slug)

    for d in digests:
        for topic in _extract_topics_from_digest(d):
            _add_topic(topic, slug="")

    for slug, info in proj_counts.items():
        if info["notes"] + info["meetings"] + info["knowledge"] > 0:
            _add_topic(info["name"], slug=slug)

    topics_list = []
    for entry in topic_acc.values():
        g_cnt = entry["generalCount"]
        p_cnt = entry["projectCount"]
        topics_list.append(
            {
                "topic": entry["topic"],
                "count": entry["count"],
                "generalCount": g_cnt,
                "projectCount": p_cnt,
                "projects": sorted(entry["projects"]),
                "kind": _classify_topic_kind(g_cnt, p_cnt),
            }
        )
    topics_list.sort(key=lambda item: (-item["count"], item["topic"].lower()))
    topics_capped = topics_list[:20]

    emerging = [
        item
        for item in topics_list
        if item["kind"] == "general_emerging" or item["generalCount"] >= 2
    ][:8]

    return {
        "period": year_month,
        "generatedAt": ts.isoformat(timespec="seconds"),
        "counts": {
            "notes": len(notes),
            "meetings": len(meetings),
            "knowledge": len(knowledge),
            "digests": len(digests),
        },
        "generalVsProject": {
            "general": gen_counts,
            "projects": proj_counts,
        },
        "topics": topics_capped,
        "emergingGeneral": emerging,
    }


def build_yearly_interest(
    monthly_docs: list[dict],
    year: str,
    *,
    now: datetime | None = None,
) -> dict:
    """Aggregate monthly snapshots into a 12-month YYYY-yearly summary."""
    ts = now or datetime.now()
    by_month = {str(doc.get("period") or ""): doc for doc in monthly_docs}

    months: list[dict] = []
    totals = {"notes": 0, "meetings": 0, "knowledge": 0, "digests": 0}
    topic_acc: dict[str, dict] = {}

    for m_idx in range(1, 13):
        key = f"{year}-{m_idx:02d}"
        doc = by_month.get(key)
        counts = (doc or {}).get("counts") or {}
        n_cnt = int(counts.get("notes") or 0)
        m_cnt = int(counts.get("meetings") or 0)
        k_cnt = int(counts.get("knowledge") or 0)
        d_cnt = int(counts.get("digests") or 0)
        totals["notes"] += n_cnt
        totals["meetings"] += m_cnt
        totals["knowledge"] += k_cnt
        totals["digests"] += d_cnt

        doc_topics = (doc or {}).get("topics") or []
        months.append(
            {
                "month": key,
                "notes": n_cnt,
                "meetings": m_cnt,
                "knowledge": k_cnt,
                "digests": d_cnt,
                "topTopics": [str(t.get("topic") or "") for t in doc_topics[:3] if t.get("topic")],
            }
        )

        for t in doc_topics:
            name = _normalize_topic(str(t.get("topic") or ""))
            if not name:
                continue
            t_key = name.lower()
            cur = topic_acc.get(t_key)
            if not cur:
                cur = {
                    "topic": name,
                    "count": 0,
                    "generalCount": 0,
                    "projectCount": 0,
                    "projects": set(),
                }
                topic_acc[t_key] = cur
            cur["count"] += int(t.get("count") or 0)
            cur["generalCount"] += int(t.get("generalCount") or 0)
            cur["projectCount"] += int(t.get("projectCount") or 0)
            for p_slug in t.get("projects") or []:
                if p_slug:
                    cur["projects"].add(str(p_slug))

    top_topics = []
    for cur in topic_acc.values():
        g_cnt = cur["generalCount"]
        p_cnt = cur["projectCount"]
        top_topics.append(
            {
                "topic": cur["topic"],
                "count": cur["count"],
                "generalCount": g_cnt,
                "projectCount": p_cnt,
                "projects": sorted(cur["projects"]),
                "kind": _classify_topic_kind(g_cnt, p_cnt),
            }
        )
    top_topics.sort(key=lambda item: (-item["count"], item["topic"].lower()))

    emerging = [
        item
        for item in top_topics
        if item["kind"] == "general_emerging" or item["generalCount"] >= 2
    ][:10]

    return {
        "year": year,
        "generatedAt": ts.isoformat(timespec="seconds"),
        "months": months,
        "totals": totals,
        "topTopics": top_topics[:25],
        "emergingGeneral": emerging,
    }


def _open_action_items_count(meetings: list[dict]) -> int:
    total = 0
    for m in meetings:
        for act in m.get("actionItems") or []:
            if isinstance(act, dict) and not act.get("done") and act.get("text"):
                total += 1
    return total


def build_active_projects_context(
    snapshot: dict,
    *,
    now: datetime | None = None,
) -> str:
    """Build profile/active-projects-context.md from visible scopes (never raw transcripts)."""
    ts = (now or datetime.now()).isoformat(timespec="seconds")
    lines: list[str] = [
        "# Active Projects Context",
        "",
        f"Updated: {ts}",
        "",
    ]

    def _append_scope_block(
        heading: str,
        *,
        notes: list[dict],
        meetings: list[dict],
        knowledge: list[dict],
        repo_paths: list[str] | None = None,
        repo_context_data: dict | None = None,
    ) -> None:
        lines.append(f"## {heading}")
        if repo_paths:
            formatted_repos = ", ".join(f"`{p}`" for p in repo_paths)
            lines.append(f"- Repo: {formatted_repos}")
        repos_list = (
            (repo_context_data or {}).get("repos")
            if isinstance(repo_context_data, dict)
            else None
        )
        if isinstance(repos_list, list):
            for repo in repos_list:
                if not isinstance(repo, dict) or not repo.get("exists", True):
                    continue
                commits = repo.get("commits") or []
                branch = repo.get("branch") or "n/a"
                latest_subj = (
                    str(commits[0].get("subject") or "")
                    if commits and isinstance(commits[0], dict)
                    else ""
                )
                hint = f" — ล่าสุด: {latest_subj}" if latest_subj else ""
                lines.append(
                    f"- Git (`{repo.get('path', '')}` · `{branch}`): {len(commits)} commits{hint}"
                )
        open_actions = _open_action_items_count(meetings)
        lines.append(
            f"- กิจกรรม: โน้ต {len(notes)} · ประชุม {len(meetings)} "
            f"(งานค้าง {open_actions}) · ความรู้ {len(knowledge)}"
        )
        if notes:
            note_titles = ", ".join(str(n.get("name") or "") for n in notes[:5])
            lines.append(f"- โน้ตล่าสุด: {note_titles}")
        if meetings:
            lines.append("- สรุปประชุมล่าสุด:")
            for m in meetings[:3]:
                title = str(m.get("title") or "ประชุม")
                date_str = str(m.get("date") or "")
                summary = re.sub(r"\s+", " ", str(m.get("summary") or "")).strip()
                snippet = summary[:180] if summary else "(ยังไม่มีสรุป)"
                lines.append(f"  - [{date_str}] {title}: {snippet}")
        if knowledge:
            k_titles = ", ".join(str(k.get("title") or "") for k in knowledge[:3])
            lines.append(f"- ความรู้ล่าสุด: {k_titles}")
        lines.append("")

    for proj in snapshot["projects"]:
        slug = proj["slug"]
        sc = f"project:{slug}"
        p_notes = [n for n in snapshot["notes"] if n.get("scope") == sc]
        p_meetings = [m for m in snapshot["meetings"] if m.get("scope") == sc]
        p_knowledge = [k for k in snapshot["knowledge"] if k.get("scope") == sc]
        repo_paths = proj.get("repoPaths") or ([proj["repoPath"]] if proj.get("repoPath") else [])
        _append_scope_block(
            f"{proj['name']} (`{slug}`)",
            notes=p_notes,
            meetings=p_meetings,
            knowledge=p_knowledge,
            repo_paths=repo_paths,
            repo_context_data=proj.get("repoContext"),
        )

    g_notes = [n for n in snapshot["notes"] if n.get("scope") == "general"]
    g_meetings = [m for m in snapshot["meetings"] if m.get("scope") == "general"]
    g_knowledge = [k for k in snapshot["knowledge"] if k.get("scope") == "general"]
    _append_scope_block(
        "General (ไม่ผูกโปรเจค)",
        notes=g_notes,
        meetings=g_meetings,
        knowledge=g_knowledge,
    )
    return "\n".join(lines).rstrip() + "\n"


def build_learning_and_growth(
    snapshot: dict,
    latest_monthly: dict | None,
    latest_yearly: dict | None,
    *,
    now: datetime | None = None,
) -> str:
    """Build 3-axis profile/learning-and-growth.md comparing reading, work, and building."""
    ts = (now or datetime.now()).isoformat(timespec="seconds")
    knowledge = snapshot["knowledge"]
    unread_k = [k for k in knowledge if not k.get("read")]
    meetings = snapshot["meetings"]
    notes = snapshot["notes"]
    projects = snapshot["projects"]

    top_topics = (
        (latest_monthly or {}).get("topics")
        or (latest_yearly or {}).get("topTopics")
        or []
    )
    emerging = (
        (latest_monthly or {}).get("emergingGeneral")
        or (latest_yearly or {}).get("emergingGeneral")
        or []
    )

    lines: list[str] = [
        "# Learning & Growth",
        "",
        f"Updated: {ts}",
        "",
        "## แกน 1: สิ่งที่สนใจอ่าน (Knowledge & Signals)",
        f"- ความรู้ทั้งหมด {len(knowledge)} รายการ (ยังไม่ได้อ่าน {len(unread_k)} รายการ)",
    ]
    if top_topics:
        topic_str = ", ".join(f"{t['topic']} ({t['count']})" for t in top_topics[:6])
        lines.append(f"- หัวข้อเด่นช่วงล่าสุด: {topic_str}")
    if emerging:
        em_str = ", ".join(f"{t['topic']} ({t['generalCount']})" for t in emerging[:5])
        lines.append(f"- ความสนใจทั่วไปที่กำลังก่อตัว: {em_str}")

    open_actions = _open_action_items_count(meetings)
    active_meeting_scopes = sorted({str(m.get("scope") or "general") for m in meetings})
    scope_label = ", ".join(active_meeting_scopes) if active_meeting_scopes else "(ยังไม่มี)"
    lines.extend(
        [
            "",
            "## แกน 2: สิ่งที่เจอในงานจริง (Meetings & Notes)",
            (
                f"- โน้ตจริง {len(notes)} ไฟล์ · ประชุมยืนยันแล้ว {len(meetings)} ครั้ง "
                f"· งานค้างจากประชุม {open_actions} รายการ"
            ),
            f"- ขอบเขตที่มีบันทึกประชุม: {scope_label}",
            "",
            "## แกน 3: สิ่งที่ลงมือสร้าง (Active Projects)",
            f"- โปรเจคที่เปิดแสดงอยู่ {len(projects)} โปรเจค",
        ]
    )
    for proj in projects[:8]:
        paths = proj.get("repoPaths") or ([proj["repoPath"]] if proj.get("repoPath") else [])
        repo_hint = f" · {', '.join(f'`{p}`' for p in paths)}" if paths else ""
        lines.append(f"  - {proj['name']} (`{proj['slug']}`){repo_hint}")

    lines.extend(["", "## ข้อสังเกตและจุดเชื่อมโยง (Signals)"])
    candidates = [t for t in emerging if int(t.get("generalCount") or 0) >= 2]
    if candidates:
        cand_names = ", ".join(f"{t['topic']} ({t['generalCount']})" for t in candidates[:5])
        lines.append(
            f"- ความสนใจใน General ที่เกิดซ้ำ (≥ 2 ครั้ง): {cand_names} "
            "— พิจารณาเชื่อมเข้าโปรเจคเดิมหรือแตกเป็นโปรเจคใหม่"
        )
    else:
        lines.append("- ยังไม่พบหัวข้อ General ที่สะสมซ้ำ ≥ 2 ครั้งในเดือนล่าสุด")
    if unread_k:
        lines.append(f"- มีความรู้ที่ยังไม่ได้เปิดอ่านค้างอยู่ {len(unread_k)} รายการในคลังความรู้")

    return "\n".join(lines).rstrip() + "\n"


def _collect_present_months(snapshot: dict, current_month: str) -> list[str]:
    months: set[str] = {current_month}
    for n in snapshot["notes"]:
        m = _extract_month_key(n.get("updatedAt") or n.get("createdAt"))
        if m:
            months.add(m)
    for mtg in snapshot["meetings"]:
        m = _extract_month_key(mtg.get("date") or mtg.get("createdAt"))
        if m:
            months.add(m)
    for k in snapshot["knowledge"]:
        m = _extract_month_key(k.get("date") or k.get("createdAt"))
        if m:
            months.add(m)
    for d in snapshot["digests"]:
        m = _extract_month_key(d.get("date"))
        if m:
            months.add(m)
    return sorted(months)


def refresh_living_profile(
    storage: WorkspaceStorage,
    *,
    now: datetime | None = None,
) -> dict:
    """Compute and atomically write monthly/yearly interests and Living Profile files."""
    ts = now or datetime.now()
    current_month = ts.strftime("%Y-%m")
    current_year = ts.strftime("%Y")

    profile_dir = storage.resolve_under_root(PROFILE_DIR)
    interests_dir = storage.resolve_under_root(f"{PROFILE_DIR}/{INTERESTS_SUBDIR}")
    profile_dir.mkdir(parents=True, exist_ok=True)
    interests_dir.mkdir(parents=True, exist_ok=True)

    snapshot = _collect_workspace_snapshot(storage)
    month_keys = _collect_present_months(snapshot, current_month)

    monthly_docs: list[dict] = []
    for ym in month_keys:
        doc = build_monthly_interest(snapshot, ym, now=ts)
        monthly_docs.append(doc)
        target = storage.resolve_under_root(f"{PROFILE_DIR}/{INTERESTS_SUBDIR}/{ym}.json")
        _atomic_write_json(target, doc)

    years = sorted({ym[:4] for ym in month_keys} | {current_year})
    yearly_docs: list[dict] = []
    for yr in years:
        y_monthly = [d for d in monthly_docs if str(d.get("period", "")).startswith(f"{yr}-")]
        y_doc = build_yearly_interest(y_monthly, yr, now=ts)
        yearly_docs.append(y_doc)
        target = storage.resolve_under_root(f"{PROFILE_DIR}/{INTERESTS_SUBDIR}/{yr}-yearly.json")
        _atomic_write_json(target, y_doc)

    latest_monthly = monthly_docs[-1] if monthly_docs else None
    latest_yearly = yearly_docs[-1] if yearly_docs else None

    active_md = build_active_projects_context(snapshot, now=ts)
    growth_md = build_learning_and_growth(snapshot, latest_monthly, latest_yearly, now=ts)

    _atomic_write_text(
        storage.resolve_under_root(f"{PROFILE_DIR}/active-projects-context.md"),
        active_md,
    )
    _atomic_write_text(
        storage.resolve_under_root(f"{PROFILE_DIR}/learning-and-growth.md"),
        growth_md,
    )

    return {
        "refreshedAt": ts.isoformat(timespec="seconds"),
        "monthsWritten": len(monthly_docs),
        "yearsWritten": len(yearly_docs),
        "profileDir": str(profile_dir),
        "latestMonth": month_keys[-1] if month_keys else current_month,
        "latestYear": years[-1] if years else current_year,
    }


def _list_interest_files(interests_dir: Path) -> tuple[list[Path], list[Path]]:
    if not interests_dir.is_dir():
        return [], []
    monthly_files: list[Path] = []
    yearly_files: list[Path] = []
    for entry in interests_dir.iterdir():
        if not entry.is_file() or entry.suffix.lower() != ".json":
            continue
        stem = entry.stem
        if stem.endswith("-yearly") and YEAR_KEY_RE.match(stem[:-7]):
            yearly_files.append(entry)
        elif re.match(r"^\d{4}-\d{2}$", stem):
            monthly_files.append(entry)
    monthly_files.sort(key=lambda p: p.stem, reverse=True)
    yearly_files.sort(key=lambda p: p.stem, reverse=True)
    return monthly_files, yearly_files


def get_interests_timeline(
    storage: WorkspaceStorage,
    *,
    mode: str = "monthly",
    year: str | None = None,
) -> dict:
    """Return persisted monthly or yearly interests timeline, auto-initializing if needed."""
    if mode not in ("monthly", "yearly"):
        raise ValueError(f"Unsupported timeline mode: {mode}")

    interests_dir = storage.resolve_under_root(f"{PROFILE_DIR}/{INTERESTS_SUBDIR}")
    monthly_files, yearly_files = _list_interest_files(interests_dir)
    if not monthly_files and not yearly_files:
        refresh_living_profile(storage)
        monthly_files, yearly_files = _list_interest_files(interests_dir)

    available_years = sorted({p.stem[:4] for p in yearly_files}, reverse=True)

    if mode == "monthly":
        months = []
        for mf in monthly_files:
            doc = _read_json(mf, None)
            if doc:
                months.append(doc)
        return {
            "mode": "monthly",
            "months": months,
            "availableYears": available_years,
        }

    selected_year = (year or "").strip()
    if not selected_year or selected_year not in available_years:
        selected_year = available_years[0] if available_years else datetime.now().strftime("%Y")

    target = storage.resolve_under_root(
        f"{PROFILE_DIR}/{INTERESTS_SUBDIR}/{selected_year}-yearly.json"
    )
    yearly_doc = _read_json(target, None)
    return {
        "mode": "yearly",
        "year": selected_year,
        "availableYears": available_years,
        "yearly": yearly_doc,
    }


def _read_profile_doc(path: Path) -> dict:
    if not path.is_file():
        return {"content": "", "updatedAt": ""}
    stat = path.stat()
    updated = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
    return {
        "content": path.read_text(encoding="utf-8", errors="replace"),
        "updatedAt": updated,
    }


def get_living_profile(storage: WorkspaceStorage) -> dict:
    """Return Living Personal Profile markdown documents, auto-initializing if missing."""
    profile_dir = storage.resolve_under_root(PROFILE_DIR)
    active_path = storage.resolve_under_root(f"{PROFILE_DIR}/active-projects-context.md")
    growth_path = storage.resolve_under_root(f"{PROFILE_DIR}/learning-and-growth.md")
    if not active_path.is_file() or not growth_path.is_file():
        refresh_living_profile(storage)

    interests_dir = storage.resolve_under_root(f"{PROFILE_DIR}/{INTERESTS_SUBDIR}")
    monthly_files, yearly_files = _list_interest_files(interests_dir)

    return {
        "profileDir": str(profile_dir),
        "activeProjectsContext": _read_profile_doc(active_path),
        "learningAndGrowth": _read_profile_doc(growth_path),
        "availableMonths": [p.stem for p in monthly_files],
        "availableYears": sorted({p.stem[:4] for p in yearly_files}, reverse=True),
    }
