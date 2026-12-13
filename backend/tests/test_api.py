"""API tests for Homebase backend."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app import config
from app.main import create_app


def make_client(tmp_path: Path) -> TestClient:
    app = create_app(data_root=tmp_path / "HomebaseData")
    return TestClient(app)


def test_health_and_default_project(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["modules"]["notes"] == "ready"

    proj_res = client.get("/api/projects")
    assert proj_res.status_code == 200
    projects = proj_res.json()["projects"]
    assert len(projects) == 1
    assert projects[0]["slug"] == "Inbox"


def test_project_and_note_lifecycle(tmp_path: Path) -> None:
    client = make_client(tmp_path)

    # Create project
    p = client.post(
        "/api/projects",
        json={
            "name": "AI Roadmap",
            "repoPath": "C:/dev/personal/ai_agent",
            "glossary": ["OpenVINO"],
        },
    )
    assert p.status_code == 200
    assert p.json()["slug"] == "AI Roadmap"

    # Create note inside project
    n = client.post("/api/notes", json={"projectSlug": "AI Roadmap", "title": "แผนงานแรก"})
    assert n.status_code == 200
    note_path = n.json()["path"]
    assert note_path.endswith(".md")

    # Write note content
    w = client.post(
        "/api/notes/write",
        json={"path": note_path, "content": "# แผนงานแรก\nทดสอบค้นหาภาษาไทยและ OpenVINO"},
    )
    assert w.status_code == 200
    assert w.json()["saved"] is True

    # Read back
    r = client.get("/api/notes/read", params={"path": note_path})
    assert r.status_code == 200
    assert "OpenVINO" in r.json()["content"]

    # Search Thai substring & English word
    s_th = client.get("/api/search", params={"q": "ทดสอบค้นหา"})
    assert s_th.status_code == 200
    assert len(s_th.json()["results"]) == 1
    assert s_th.json()["results"][0]["path"] == note_path

    s_en = client.get("/api/search", params={"q": "OpenVINO"})
    assert s_en.status_code == 200
    assert len(s_en.json()["results"]) == 1

    # Upload image asset and verify serving + inline export
    up = client.post(
        "/api/notes/assets",
        data={"notePath": note_path},
        files={"file": ("shot.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert up.status_code == 200
    rel_img = up.json()["relativePath"]
    assert rel_img.startswith("แผนงานแรก.assets/")

    img_get = client.get("/api/notes/assets/file", params={"notePath": note_path, "rel": rel_img})
    assert img_get.status_code == 200
    assert img_get.content.startswith(b"\x89PNG")

    # Save content referencing image then rename note -> image folder & link follow
    client.post("/api/notes/write", json={"path": note_path, "content": f"![pic]({rel_img})"})
    renamed = client.post("/api/notes/rename", json={"path": note_path, "newTitle": "Renamed Note"})
    assert renamed.status_code == 200
    new_path = renamed.json()["path"]
    assert new_path != note_path

    # Ghost-file guard: writing to old path with mustExist=True must NOT recreate old file
    ghost = client.post(
        "/api/notes/write",
        json={"path": note_path, "content": "ghost", "mustExist": True},
    )
    assert ghost.status_code == 200
    assert ghost.json()["saved"] is False
    assert ghost.json()["reason"] == "missing"

    # Renamed note has updated asset link and inline-images embeds base64
    after_rename = client.get("/api/notes/read", params={"path": new_path}).json()["content"]
    assert "Renamed%20Note.assets/" in after_rename
    inlined = client.post(
        "/api/notes/inline-images", json={"path": new_path, "content": after_rename}
    )
    assert inlined.status_code == 200
    assert "data:image/png;base64," in inlined.json()["content"]

    # Move note to Inbox
    moved = client.post(
        "/api/notes/move", json={"path": new_path, "targetProjectSlug": "Inbox"}
    )
    assert moved.status_code == 200
    assert moved.json()["projectSlug"] == "Inbox"


def test_history_and_session_and_path_traversal(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    n = client.post("/api/notes", json={"projectSlug": "Inbox", "title": "hist"}).json()
    note_path = n["path"]

    # Save explicit snapshot
    snap = client.post(
        "/api/notes/history/save", json={"path": note_path, "content": "version 1"}
    )
    assert snap.status_code == 200
    assert snap.json()["saved"] is True

    snaps = client.get("/api/notes/history", params={"path": note_path}).json()["snapshots"]
    assert len(snaps) == 1
    snap_content = client.get(
        "/api/notes/history/read", params={"path": snaps[0]["path"]}
    ).json()["content"]
    assert snap_content == "version 1"

    # Session round-trip
    put_s = client.put("/api/session", json={"tabs": [{"id": "t1", "notePath": note_path}]})
    assert put_s.status_code == 200
    got_s = client.get("/api/session").json()["session"]
    assert got_s["tabs"][0]["notePath"] == note_path

    # Path traversal blocked
    bad = client.get("/api/notes/read", params={"path": "../../Windows/win.ini"})
    assert bad.status_code == 400


def test_default_data_root_fallback_and_env_precedence(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(config.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.delenv("HOMEBASE_DATA_DIR", raising=False)
    monkeypatch.delenv("PLAINMARK_DATA_DIR", raising=False)

    # Fresh install -> HomebaseData
    assert config.default_data_root() == (tmp_path / "HomebaseData").resolve()

    # Existing v2 PlainMarkData without HomebaseData -> safe fallback
    legacy_dir = tmp_path / "PlainMarkData"
    legacy_dir.mkdir()
    assert config.default_data_root() == legacy_dir.resolve()

    # Once HomebaseData exists, HomebaseData wins
    homebase_dir = tmp_path / "HomebaseData"
    homebase_dir.mkdir()
    assert config.default_data_root() == homebase_dir.resolve()

    # Env vars: PLAINMARK_DATA_DIR fallback and HOMEBASE_DATA_DIR precedence
    env_legacy = tmp_path / "EnvPlainMark"
    env_homebase = tmp_path / "EnvHomebase"
    monkeypatch.setenv("PLAINMARK_DATA_DIR", str(env_legacy))
    assert config.default_data_root() == env_legacy.resolve()

    monkeypatch.setenv("HOMEBASE_DATA_DIR", str(env_homebase))
    assert config.default_data_root() == env_homebase.resolve()


def test_project_multi_folder_and_patch_clearing(tmp_path: Path) -> None:
    import json

    client = make_client(tmp_path)

    # Create project with multiple folders (including duplicates/whitespace)
    created = client.post(
        "/api/projects",
        json={
            "name": "Multi Repo",
            "repoPaths": [" C:\\dev\\alpha ", "C:\\dev\\beta", "c:\\dev\\alpha", ""],
        },
    )
    assert created.status_code == 200
    body = created.json()
    assert body["repoPaths"] == ["C:\\dev\\alpha", "C:\\dev\\beta"]
    assert body["repoPath"] == "C:\\dev\\alpha"

    # Rename-only PATCH preserves repoPaths
    renamed = client.patch("/api/projects/Multi Repo", json={"name": "Multi Repo V2"})
    assert renamed.status_code == 200
    assert renamed.json()["repoPaths"] == ["C:\\dev\\alpha", "C:\\dev\\beta"]
    assert renamed.json()["repoPath"] == "C:\\dev\\alpha"

    # Update repoPaths (add/remove)
    updated = client.patch(
        "/api/projects/Multi Repo V2",
        json={"repoPaths": ["C:\\dev\\beta", "C:\\dev\\gamma"]},
    )
    assert updated.status_code == 200
    assert updated.json()["repoPaths"] == ["C:\\dev\\beta", "C:\\dev\\gamma"]
    assert updated.json()["repoPath"] == "C:\\dev\\beta"

    # Clear with repoPaths: []
    cleared = client.patch("/api/projects/Multi Repo V2", json={"repoPaths": []})
    assert cleared.status_code == 200
    assert cleared.json()["repoPaths"] == []
    assert cleared.json()["repoPath"] is None

    # Set via legacy repoPath then clear with repoPath: null
    set_single = client.patch(
        "/api/projects/Multi Repo V2", json={"repoPath": "C:\\dev\\single"}
    )
    assert set_single.status_code == 200
    assert set_single.json()["repoPaths"] == ["C:\\dev\\single"]
    cleared_null = client.patch("/api/projects/Multi Repo V2", json={"repoPath": None})
    assert cleared_null.status_code == 200
    assert cleared_null.json()["repoPaths"] == []
    assert cleared_null.json()["repoPath"] is None

    # Backward compatibility: legacy project.json with only repoPath
    legacy_dir = tmp_path / "HomebaseData" / "projects" / "LegacyProj"
    (legacy_dir / "notes").mkdir(parents=True)
    (legacy_dir / "project.json").write_text(
        json.dumps({"slug": "LegacyProj", "name": "LegacyProj", "repoPath": "D:\\legacy"}),
        encoding="utf-8",
    )
    listed = client.get("/api/projects").json()["projects"]
    legacy = next(p for p in listed if p["slug"] == "LegacyProj")
    assert legacy["repoPath"] == "D:\\legacy"
    assert legacy["repoPaths"] == ["D:\\legacy"]


def test_scratch_scope_isolation_and_folder_picker_endpoint(
    tmp_path: Path, monkeypatch
) -> None:
    from app import main as app_main

    client = make_client(tmp_path)
    client.post("/api/projects", json={"name": "MentorOS"})

    s_gen = client.post(
        "/api/scratches", json={"title": "General Draft", "content": "g"}
    )
    assert s_gen.status_code == 200
    assert s_gen.json()["scope"] == "general"

    s_proj = client.post(
        "/api/scratches",
        json={"title": "Mentor Draft", "content": "m", "scope": "project:MentorOS"},
    )
    assert s_proj.status_code == 200
    assert s_proj.json()["scope"] == "project:MentorOS"

    # Filtered listing by scope
    gen_list = client.get("/api/scratches", params={"scope": "general"}).json()["scratches"]
    assert [s["title"] for s in gen_list] == ["General Draft"]

    proj_list = client.get("/api/scratches", params={"scope": "project:MentorOS"}).json()[
        "scratches"
    ]
    assert [s["title"] for s in proj_list] == ["Mentor Draft"]

    # Read and rename preserve scope
    read_proj = client.get("/api/scratches/Mentor Draft").json()
    assert read_proj["scope"] == "project:MentorOS"
    updated_proj = client.put(
        "/api/scratches/Mentor Draft",
        json={"content": "m2", "title": "Mentor Draft 2"},
    )
    assert updated_proj.status_code == 200
    assert updated_proj.json()["scope"] == "project:MentorOS"

    # Project rename updates scratch scope
    renamed_proj = client.patch("/api/projects/MentorOS", json={"name": "MentorOS V2"})
    assert renamed_proj.status_code == 200
    after_rename = client.get("/api/scratches/Mentor Draft 2").json()
    assert after_rename["scope"] == "project:MentorOS V2"

    # Native folder picker endpoint (selected & cancelled)
    monkeypatch.setattr(app_main, "_pick_folder_native", lambda initial=None: "C:\\dev\\picked")
    picked = client.post("/api/system/pick-folder", json={"initialPath": "C:\\dev"})
    assert picked.status_code == 200
    assert picked.json() == {"path": "C:\\dev\\picked", "cancelled": False}

    monkeypatch.setattr(app_main, "_pick_folder_native", lambda initial=None: None)
    cancelled = client.post("/api/system/pick-folder", json={})
    assert cancelled.status_code == 200
    assert cancelled.json() == {"path": None, "cancelled": True}


def test_health_freshness_picker_script_and_error_logger(tmp_path: Path) -> None:
    import ast

    from app import main as app_main

    data_root = tmp_path / "HomebaseData"
    app = create_app(data_root=data_root)
    client = TestClient(app)

    health = client.get("/api/health").json()
    assert isinstance(health["pid"], int) and health["pid"] > 0
    assert isinstance(health["startedAt"], (int, float)) and health["startedAt"] > 0
    assert isinstance(health["codeMtime"], (int, float)) and health["codeMtime"] > 0
    assert isinstance(health["distMtime"], (int, float))

    preflight_src = app_main._build_folder_picker_script(run_dialog=False)
    ast.parse(preflight_src)
    assert "UseDescriptionForTitle" not in preflight_src
    assert "PICKER_PREFLIGHT_OK" in preflight_src

    app_main._log_app_error(data_root, "unit.test", RuntimeError("boom line1\nline2"))
    err_log = data_root / "logs" / "app-errors.log"
    assert err_log.is_file()
    log_text = err_log.read_text(encoding="utf-8")
    assert "[unit.test]" in log_text
    assert "boom line1 line2" in log_text
