# Homebase

แอปจดโน้ต Markdown แยกตามโปรเจคที่ทำงานในเครื่องแบบออฟไลน์และลื่นแบบ Windows Notepad พร้อมต่อยอดเป็นระบบ Insights, Meeting Intelligence และ Knowledge Hub

**เวอร์ชันล่าสุด: 0.9.97**

> **งานของคุณไม่มีวันหาย** — ทุกอย่างถูกบันทึกเป็นไฟล์ `.md` และ `.json` จริงบนดิสก์อัตโนมัติ ปิดหน้าต่างได้ทันที เปิดใหม่ทุกอย่างยังอยู่ครบ

## ดาวน์โหลดและติดตั้ง (Windows)

Homebase v2 ทำงานผ่าน Local FastAPI (`127.0.0.1:4985`) + หน้าต่าง Microsoft Edge App Mode (`--app=http://127.0.0.1:4985`) เพื่อหลีกเลี่ยงปัญหา Windows Smart App Control บล็อกไฟล์ `.exe` ที่ไม่มีลายเซ็น

- **ดาวน์โหลดจากหน้า [Releases](../../releases):** แตกไฟล์ `Homebase-<version>-windows-local.zip` (หรือ clone repo แล้ว build `dist/` ตามหัวข้อด้านล่าง)
- **เตรียมสภาพแวดล้อม Backend ครั้งแรก:** รัน `uv sync --directory backend`
- **เปิดแอป:** ดับเบิลคลิก `Homebase.cmd` (หรือรัน `powershell -ExecutionPolicy Bypass -File .\start-homebase.ps1`) ตัวเปิดจะตรวจและรีสตาร์ท backend อัตโนมัติหากโค้ดหรือ `dist/` ใหม่กว่าเซิร์ฟเวอร์ที่ค้างอยู่
- **ติดตั้ง Shortcut บน Desktop และ Start Menu (แนะนำ):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\scripts\install-desktop-app.ps1
  ```
  (สคริปต์จะลบ `PlainMark.lnk` เดิมออกและสร้าง `Homebase.lnk` ให้อัตโนมัติ)

## ฟีเจอร์หลัก

- **Project-First Workspace (`ภาพรวม` + โปรเจค)** — แยกขอบเขตระหว่าง `ภาพรวม` (`ทั่วไป` / `ทุกโปรเจค`) กับแต่ละโปรเจคที่ผูกโฟลเดอร์โค้ด/Git ได้หลายโฟลเดอร์ พร้อมซ่อนโปรเจคชั่วคราว และแถบ 4 หมวด (`Insights`, `Notes`, `Meetings`, `Knowledge`) รวมถึงลิ้นชักผู้ช่วย AI ที่แยกบริบทตามขอบเขต
- **Insights, Sticky Board & Daily Sync** — สรุปสถานะแบบ Change-Only (เช็ก `source_hash` ก่อนเรียก AI เพื่อไม่เปลืองโทเค็น), กระดานแผ่นแปะโน้ต (Pinboard ⇄ คอลัมน์งาน) พร้อมป็อปอัปเหตุผลเมื่อปิดและกู้คืนได้, ไทม์ไลน์ความสนใจรายเดือน/ปี (`profile/`), และตัวตั้งเวลาอัปเดตอัตโนมัติรายวัน (05:00) สแกน repo 30 commits ล่าสุด + Nightly Backup
- **Notes (ลื่นแบบ Windows Notepad)** — CodeMirror 6 + Multi-Tab แยกตามโปรเจคและภาพรวม, แยก `โน้ตจริง` ออกจาก `ร่างชั่วคราว (scratch/)`, สลับโหมด `Formatted ⇄ Syntax`, แถบจัดรูปแบบแนวนอนแถวเดียว, `Find & Replace` ด้านขวา, วาง/ลากรูปลงโฟลเดอร์ `.assets\`, ประวัติเวอร์ชัน `.history\`, เขียนไฟล์ด้วย atomic write + ghost guard (`mustExist=True`), และค้นหา SQLite FTS5 รองรับคำไทย (`OpenThai2.0-LATTE-WordSeg-Lite` + `PyThaiNLP newmm` fallback)
- **Meetings (Local-First)** — โครง 2 ระดับ (หน้ารวม → หน้าละเอียด), เฝ้าโฟลเดอร์ไฟล์อัดเข้า `inbox/` พร้อมกดยืนยันหรือ `ไม่เกี่ยวข้อง`, ถอดเสียงออฟไลน์ด้วย `Pruksa v2.0 INT8` + Silero VAD + กฎแก้ศัพท์ B1 (`terms.py`), แยกผู้พูด (`Nemotron` + `WeSpeaker` voiceprints) ที่ลบเสียงรายคนได้, แคปสไลด์ + OCR (`OpenThai 2.1` / `Typhoon OCR`), ค่าเริ่มต้น `local_only`
- **Knowledge Hub** — เก็บลิงก์ Web, YouTube, PDF และรูปภาพแบ่งตามวัน พร้อมสรุปย่อรายชิ้น (LM Studio / CLI) และ Daily Digest รายวัน
- **Settings 6 หมวด** — `ทั่วไปและหน้าตา` (ธีม Light/Dark/System, สีหลัก, ฟอนต์, ขนาด), `ผู้ช่วย AI` (LM Studio + Local CLIs เช่น `claude`, `codex`, `grok`, `agy`, `opencode` ระดับ `low`/`high`/`max` ค่าเริ่มต้น `#max`), `อัปเดตอัตโนมัติ`, `ประชุมและเสียง`, `ที่เก็บและโน้ต`, และ `เชื่อมต่อบัญชี`

## Build จากซอร์สโค้ด

ต้องมี:

- Node.js 20+
- Python 3.13 + [`uv`](https://docs.astral.sh/uv/)
- Microsoft Edge (หรือ Google Chrome) สำหรับหน้าต่าง `--app`

```powershell
git clone <URL ของ repo นี้>
cd Homebase
npm.cmd ci
npm.cmd run build
uv sync --directory backend
```

เมื่อ build เสร็จจะได้ไฟล์หน้าเว็บที่ `dist/` ซึ่ง FastAPI backend (`127.0.0.1:4985`) จะเสิร์ฟให้โดยอัตโนมัติเมื่อเปิดผ่าน `Homebase.cmd` หรือ `Homebase.lnk`

> **หมายเหตุ:** โฟลเดอร์ `src-tauri/` เป็น shell รุ่น v1 เดิมที่เก็บไว้เป็นอ้างอิงที่ branch `legacy/v1-tauri` / tag `v0.9.97` เท่านั้น

## Development และชุดตรวจสอบ

```powershell
# รัน backend + frontend แยกเทอร์มินัลระหว่างพัฒนา
uv run --directory backend python -m uvicorn app.main:app --host 127.0.0.1 --port 4985 --reload
npm.cmd run dev                                 # frontend dev server ที่ http://127.0.0.1:1420

# ชุดทดสอบและตรวจของจริง
python scripts/verify_all.py                    # ครบทุกด่าน (unit + build + lint + real OS/HTTP smoke + Edge E2E)
python scripts/verify_all.py --quick            # เฉพาะ map check + vitest + pytest + ruff
npm.cmd test                                    # frontend unit tests (vitest)
npm.cmd run build                               # TypeScript check + Vite bundle
uv run --directory backend python -m pytest -v  # backend API & storage tests
uv run --directory backend ruff check app tests # backend Python lint
python scripts/smoke_check.py                   # real Windows/Git + live HTTP smoke
node scripts/e2e_smoke.cjs                      # Playwright + Edge real browser E2E
```

## โครงสร้างโค้ด

```text
src/
├─ App.tsx         โครงแอปหลัก (Project Rail, TopNavBar 4 แท็บ, Drawer, Modals)
├─ components/     UI ทุกหมวด (InsightsView, NotesSidebar, EditorPane, MeetingsView, KnowledgeView, SettingsView, StickyBoard ฯลฯ)
├─ hooks/          hooks ระดับแอป (useAppShortcuts, useAppZoom, useSessionPersistence)
├─ lib/            logic ล้วน (api, aiCatalog, noteService, markdownEngine, imageAssets, tableFormat, session ฯลฯ)
├─ store/          zustand stores (docStore, notesStore, settingsStore)
└─ styles/         ธีมและสไตล์ (v5.css, theme.css, app.css, preview.css)

backend/app/
├─ main.py         FastAPI endpoints + static SPA serving + error logger + native folder picker
├─ storage.py      จัดการไฟล์บนดิสก์ (atomic write, projects multi-folder, scratches, settings, closed items)
├─ db.py / wordseg.py    SQLite FTS5 index + ตัวตัดคำไทย
├─ asr.py / diarize.py / voiceprint.py / ocr.py / terms.py   Pipeline ประชุมออฟไลน์ + กฎแก้ศัพท์ B1
├─ knowledge.py / summarize.py / nightly.py / repo_context.py / profile.py   Knowledge, AI CLIs, Daily Sync & Living Profile
└─ backup.py / privacy.py / watcher.py / config.py   สำรองข้อมูล, Privacy Gate, Watch Folder และ path config
```

## Release ผ่าน GitHub Actions

push tag รูปแบบ `v*` (เช่น `v0.9.98`) → workflow `Release` จะรัน test ทั้ง frontend/backend, build `dist/`, แพ็กไฟล์ `Homebase-<tag>-windows-local.zip` และสร้าง draft release พร้อมไฟล์แนบให้อัตโนมัติ

## ที่เก็บข้อมูล

ค่าเริ่มต้นอยู่ที่ `C:\Users\<user>\HomebaseData\` (หรือกำหนดผ่าน `HOMEBASE_DATA_DIR`; ใช้ `~\PlainMarkData` เป็น fallback อัตโนมัติเฉพาะเมื่อยังไม่มี `~\HomebaseData`):

| ข้อมูล | ตำแหน่ง |
|---|---|
| พื้นที่ทั่วไป | `HomebaseData\general\` (`notes\`, `meetings\`, `knowledge\`, `board.json`) |
| พื้นที่รายโปรเจค | `HomebaseData\projects\<slug>\` (`project.json`, `notes\`, `meetings\`, `knowledge\`, `board.json`) |
| กระดาษร่างชั่วคราว | `HomebaseData\scratch\` (แยก scope, ไม่รวมใน AI Insights) |
| รูปที่แทรกในโน้ต | `<notes>\<ชื่อโน้ต>.assets\` |
| ประวัติเวอร์ชันของโน้ต | `<notes>\.history\<ชื่อโน้ต>\<เวลา>.md` |
| ข้อมูลกลาง & ตั้งค่า | `shared\voiceprints\`, `shared\contacts.json`, `settings.json`, `session.json`, `closed_log.json`, `cli_models_cache.json` |
| Search Index (สร้างใหม่ได้) | `HomebaseData\homebase.sqlite` |

## คีย์ลัด

| คีย์ | การทำงาน |
|---|---|
| `Ctrl+N` / `Ctrl+O` | โน้ตใหม่ / เปิดไฟล์ |
| `Ctrl+S` / `Ctrl+Shift+S` | บันทึกทันที / บันทึกทุกแท็บ |
| `Ctrl+W` | ปิดแท็บปัจจุบัน |
| `Ctrl+F` / `Ctrl+H` | ค้นหา / แทนที่ในโน้ต |
| `Ctrl+G` | ไปยังบรรทัด |
| `Ctrl+K` / `Ctrl+P` / `Ctrl+Shift+K` | ค้นหาด่วนข้ามโน้ตและเอกสาร |
| `Ctrl+\` | พับ / กางแถบรายการโน้ต |
| `Ctrl+Shift+M` | สลับโหมด `Formatted ⇄ Syntax` |
| `Ctrl+=` / `Ctrl+-` / `Ctrl+0` / `Ctrl` + ลูกกลิ้งเมาส์ | ซูมเข้า / ซูมออก / รีเซ็ต 100% |
