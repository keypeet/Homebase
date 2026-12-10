# Homebase

Simple Markdown Note Editor: พิมพ์ง่ายเหมือน Notepad พร้อม Markdown Preview แบบเรียลไทม์

**เวอร์ชันล่าสุด: 0.9.97**

> **งานของคุณไม่มีวันหาย** — ทุกอย่างที่พิมพ์ถูกบันทึกอัตโนมัติเสมอ ปิดแอปด้วยกากบาทได้เลย เปิดใหม่ทุกอย่างยังอยู่เหมือนเดิม ทำงานแบบ offline 100%

## ดาวน์โหลดและติดตั้ง (Windows)

Homebase v2 ทำงานผ่าน Local FastAPI + หน้าต่าง Microsoft Edge App Mode (`--app=http://127.0.0.1:4985`) เพื่อหลีกเลี่ยงปัญหา Windows Smart App Control บล็อกไฟล์ `.exe` ที่ไม่มีลายเซ็น

- **ดาวน์โหลดจากหน้า [Releases](../../releases):** แตกไฟล์ `Homebase-<version>-windows-local.zip` (หรือ clone repo แล้ว build `dist/` ตามหัวข้อด้านล่าง)
- **เตรียมสภาพแวดล้อม Backend ครั้งแรก:** รัน `uv sync --directory backend`
- **เปิดแอป:** ดับเบิลคลิก `Homebase.cmd` (หรือรัน `powershell -ExecutionPolicy Bypass -File .\start-homebase.ps1`)
- **ติดตั้ง Shortcut บน Desktop และ Start Menu (แนะนำ):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\scripts\install-desktop-app.ps1
  ```
  (สคริปต์จะลบ `PlainMark.lnk` เดิมออกและสร้าง `Homebase.lnk` ให้อัตโนมัติ)

## ฟีเจอร์

- **Editor + Live Preview** — CodeMirror 6 + markdown-it + highlight.js (sanitize ด้วย DOMPurify)
- **โหมด Full (Live Markdown แบบ Typora)** — พิมพ์ใน editor เดียว เห็นผลจัดฟอร์แมตทับ syntax ทันที
  (ซ่อน `#`, `**`, `` ` `` ฯลฯ ยกเว้นบรรทัดที่ cursor อยู่ซึ่งโชว์ raw text ให้แก้ไขได้ปกติ)
  รูปภาพและตารางแสดงผลจริงในเนื้อบรรทัด ไม่ต้องสลับไป Preview
- **Toolbar จัดรูปแบบ** — Heading, Bold, Italic, Table, Code Block, Link, Image, List ฯลฯ ไม่ต้องจำ syntax
  Bold/Italic/Code/Strikethrough **ซ้อนกันได้** และ **กดซ้ำเพื่อถอดออก (toggle)** ใช้กับหลายบรรทัด/หลายเซลล์ตารางพร้อมกันได้
- **จัดตารางอัตโนมัติ** — พิมพ์แถว `| ... |` เองแล้วลืมแถวคั่นหรือจัดคอลัมน์ไม่ตรง กดปุ่ม Table (หรือ `Ctrl+Shift+T`)
  ขณะ cursor อยู่ในตารางเพื่อจัดระเบียบให้ถูกต้องทันที ในโหมด Full จะมีปุ่ม "⚡ จัดให้เป็นตาราง" ขึ้นให้กดตรงจุดที่ตารางยังไม่สมบูรณ์
- **แก้ตารางแบบ Grid (โหมด Full)** — คลิกช่องแล้วพิมพ์แก้ได้โดยตรงเหมือน Word/Excel, `Tab`/`Enter` เดินช่องถัดไป
  (อยู่ช่องสุดท้ายแล้วกด = เพิ่มแถวใหม่ให้อัตโนมัติ), `Shift+Tab` ย้อนกลับ, `Esc` ออกจากช่อง
  แทรกตารางใหม่ทุกช่องว่างเปล่า ไม่มี placeholder ให้ลบ — และมีปุ่ม "แก้ md" (ตอน hover) สลับไปแก้เป็น Markdown ดิบเพื่อเพิ่ม/ลบแถว-คอลัมน์
- **Slash Command** — พิมพ์ `/` แล้วเลือกคำสั่ง (Heading, Table, Quote, Image, Code, Todo, Link ฯลฯ)
  ค้นหาแบบ fuzzy ได้ทั้งอังกฤษและไทย เช่น `/ตาราง` — เพิ่มทุกอย่างได้โดยไม่ต้องแตะเมาส์
- **Smart Auto-format** — กด Enter ท้ายบรรทัด list/checklist/quote แล้วต่อ marker ให้เอง
  (ordered list นับเลขต่อให้) กด Enter บนรายการว่างเพื่อออกจาก list, พิมพ์ `[]` + space = เช็คบ็อกซ์
- **Paste Anything** — วางจาก Word / Excel / เว็บ แล้วแปลงเป็น Markdown อัตโนมัติ
  (ตาราง Excel → Markdown Table, ลิงก์/หัวข้อ/ตัวหนา คงรูปแบบครบ)
- **Floating Toolbar** — เลือกข้อความแล้วแถบ Bold / Italic / Link / Code / H1 ลอยขึ้นเหนือ selection
- **Hover Preview** — ชี้เมาส์ค้างบน Markdown ใน editor (รูป ตาราง ลิงก์ โค้ด quote) เห็นผลจริงตรงจุดนั้น
- **Auto Detect Content ใน Preview** — ย่อหน้าที่มีแค่ลิงก์เดียวแสดงเป็น card สวยๆ โดยไม่แก้ Markdown:
  YouTube → Video Card (มี thumbnail), GitHub repo → Repository Card, `.pdf` → File Card, อีเมล → Mail Card
- **กลุ่มโน้ต (แผงด้านขวา)** — คลิกหัวกลุ่มเพื่อเลือกกลุ่ม (มีไฮไลต์) แล้วกด New / `Ctrl+N`
  โน้ตใหม่จะเข้ากลุ่มที่เลือกอยู่ (เปิดโน้ตไหนการเลือกก็ตามไปกลุ่มนั้น — ยังไม่ได้เลือก → เข้ากลุ่มรายวัน)
  สร้างกลุ่มตั้งชื่อเอง เปลี่ยนชื่อ/ย้าย/ลบได้
  เก็บเป็นไฟล์ `.md` จริงใน `<โฟลเดอร์เก็บโน้ต>\<ชื่อกลุ่ม>\` เปิดด้วยโปรแกรมอื่นหรือสำรองได้ทันที
- **เลือกโฟลเดอร์เก็บโน้ตเองได้** — ค่าเริ่มต้นคือ `C:\Users\<user>\HomebaseData` (หรือ `HOMEBASE_DATA_DIR`) กดปุ่มโฟลเดอร์ท้ายแผงโน้ตเพื่อดูตำแหน่งเก็บโน้ต หรือใช้ปุ่มนำเข้าโน้ตเดิม (`Documents\PlainMark`)
  (เช่น เปลี่ยนเป็น `Downloads\MyNotes`) กลุ่มโน้ตจะถูกเก็บเป็น sub-folder ในโฟลเดอร์ที่เลือก
  พร้อมตัวเลือกย้ายโน้ตเดิมทั้งหมดไปที่ใหม่ให้อัตโนมัติ
- **Auto-save เสมอ** — เนื้อหา ไฟล์ที่เปิดค้าง และสถานะล่าสุดถูกบันทึกตลอด รวมถึงตอนกดปิดหน้าต่าง
- **ประวัติเวอร์ชันของโน้ต (History)** — กดปุ่ม "ประวัติ" ที่หัว Editor เพื่อดู snapshot เก่าของโน้ตปัจจุบัน
  ระบบเก็บ snapshot อัตโนมัติเป็นระยะระหว่างแก้ไข คลิกดูเนื้อหาเวอร์ชันเก่าก่อนแล้วกด "กู้คืน" เพื่อย้อนทั้งโน้ตกลับได้
  (เนื้อหาปัจจุบันจะถูกเก็บเข้าประวัติก่อนกู้คืนเสมอ — ไม่หาย) ตั้งรอบเวลาเก็บและจำนวนเวอร์ชันสูงสุดได้เอง
  (ค่าเริ่มต้น 5 นาที / เก็บ 30 เวอร์ชัน) เก็บเป็นไฟล์ `.md` จริงในโฟลเดอร์ `.history\` ข้างโน้ต
- **ซ่อน / เลิกซ่อนโน้ตและกลุ่ม** — กดปุ่มรูปตาเพื่อซ่อนโน้ตหรือกลุ่มออกจากแถบข้าง โดย**ไฟล์จริงบนดิสก์ไม่ถูกแตะต้อง**
  เปิดแผง "รายการที่ซ่อน" (ไอคอนรูปตาในแถบกิจกรรมซ้าย) เพื่อดูและกด "เลิกซ่อน" ให้กลับมาแสดง — สถานะจำไว้ถาวร
- **ตั้งชื่อโน้ตอัตโนมัติจากบรรทัดแรก** — โน้ตใหม่เริ่มชื่อ "new note" แล้วเปลี่ยนตามหัวเรื่องที่พิมพ์ให้เอง (สูงสุด 30 ตัวอักษร)
- **วางรูปจากคลิปบอร์ด / ลากวาง** — บันทึกเป็นไฟล์จริงในโฟลเดอร์ `<ชื่อโน้ต>.assets\` ข้างโน้ต แล้วอ้างอิงด้วย path relative
  (โน้ตเบา ก็อป/สำรองพร้อมรูปได้ทั้งชุด — โฟลเดอร์ `.assets` ย้าย/เปลี่ยนชื่อตามโน้ตอัตโนมัติ)
- **Open / Save / Export** `.md` และ `.txt` — Export `.md` ฝังรูปเป็น base64 ในตัวไฟล์อัตโนมัติ ได้ไฟล์เดียวส่งต่อได้เลยโดยไม่ต้องแนบโฟลเดอร์ `.assets`
- **ซูมขยาย/ย่อทั้งแอป** — `Ctrl` + ลูกกลิ้งเมาส์, `Ctrl+=` / `Ctrl+-` / `Ctrl+0` (รีเซ็ต)
  หรือปุ่ม − / + ที่แถบสถานะด้านล่าง (50%–250% จำค่าไว้ข้ามการเปิดแอป)
- **ธีม Light / Dark / System** — จำค่าที่ตั้งไว้ข้ามการเปิดแอป
- **Activity Bar (แถบไอคอนซ้ายสุด)** — สลับ "โน้ตของฉัน" / "รายการที่ซ่อน" และปุ่มสลับธีมได้จากที่เดียว
- **แถบข้างปรับความกว้างได้** — ลากขอบเพื่อย่อ/ขยาย (200–520px) และจำค่าไว้ข้ามการเปิดแอป
- **จำตำแหน่ง scroll แยกรายไฟล์** — สลับโน้ตไปมาแล้วกลับมาอยู่จุดเดิม ไม่เด้งขึ้นบนสุด
- **ปรับขนาดหน้าต่างได้อิสระ** — ย่อ/ขยาย/maximize ได้ (ขนาดต่ำสุด 760×520)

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

> **หมายเหตุ:** โฟลเดอร์ `src-tauri/` เป็น shell รุ่น v1 เดิมบน `main` ที่เก็บไว้เป็นอ้างอิงเท่านั้น

## Development

```powershell
# รัน backend + frontend แยกเทอร์มินัลระหว่างพัฒนา
uv run --directory backend python -m uvicorn app.main:app --host 127.0.0.1 --port 4985 --reload
npm.cmd run dev                                 # frontend dev server ที่ http://127.0.0.1:1420

# ชุดทดสอบและตรวจโค้ด
npm.cmd test                                    # frontend unit tests (vitest)
npm.cmd run build                               # TypeScript check + Vite bundle
uv run --directory backend python -m pytest -v  # backend API & storage tests
uv run --directory backend ruff check app tests # backend Python lint
```

## โครงสร้างโค้ด (สำหรับพัฒนาต่อ)

```
src/
├─ lib/          logic ล้วน ไม่ผูก UI — มี unit test คู่กันเกือบทุกไฟล์
│   ├─ platform.ts   จุดเดียวที่เช็ค/โหลดโมดูล Tauri (ไฟล์อื่นห้าม import Tauri ตรง)
│   ├─ paths.ts      helper จัดการ path (baseName / pathSegments)
│   ├─ dateFormat.ts helper จัดรูปแบบวันที่-เวลา (ใช้ร่วมชื่อไฟล์ snapshot กับป้ายเวลา)
│   ├─ noteService.ts  อ่าน-เขียน-ย้ายไฟล์โน้ต + snapshot ประวัติเวอร์ชันทั้งหมด
│   ├─ imageAssets.ts  บันทึกรูปเป็นไฟล์ข้างโน้ตในโฟลเดอร์ .assets
│   ├─ tableFormat.ts  จัดระเบียบบล็อกตาราง GFM (fixTableBlock / tableRowOf)
│   └─ session.ts    บันทึก/กู้คืน session (งานไม่มีวันหาย)
├─ store/        zustand stores: docStore (เอกสาร), notesStore (กลุ่มโน้ต), settingsStore (ตั้งค่า)
├─ hooks/        hooks ระดับแอป: zoom, session autosave, คีย์ลัด, render markdown
└─ components/
    ├─ editor/          ส่วนขยาย CodeMirror (slash menu, floating toolbar, live markdown, paste/drop ฯลฯ)
    ├─ toolbar/         นิยามเครื่องมือจัดรูปแบบ + คีย์ลัด (toolConfig — source of truth เดียว)
    ├─ notes/           แผงกลุ่มโน้ต (NotesGroup, useNotesRoot)
    ├─ NoteHistory.tsx      ปุ่ม/แผงประวัติเวอร์ชันของโน้ต
    └─ HiddenItemsPanel.tsx แผงรายการที่ซ่อน (ดู/เลิกซ่อนโน้ตและกลุ่ม)
```

## Release ผ่าน GitHub Actions

push tag รูปแบบ `v*` (เช่น `v0.9.98`) → workflow `Release` จะรัน test ทั้ง frontend/backend, build `dist/`, แพ็กไฟล์ `Homebase-<tag>-windows-local.zip` และสร้าง draft release พร้อมไฟล์แนบให้อัตโนมัติ ตรวจแล้วกด Publish ได้เลย

## ที่เก็บข้อมูล

| ข้อมูล | ตำแหน่ง |
|---|---|
| โน้ตทั้งหมด | `C:\Users\<user>\HomebaseData\` (ค่าเริ่มต้น — หรือกำหนดผ่าน `HOMEBASE_DATA_DIR`) |
| รูปที่แทรกในโน้ต | `<กลุ่ม>\<ชื่อโน้ต>.assets\` (ข้างไฟล์โน้ต) |
| ประวัติเวอร์ชันของโน้ต | `<กลุ่ม>\.history\<ชื่อโน้ต>\<เวลา>.md` |
| session ล่าสุด (กันงานหาย) | `HomebaseData\session.json` + `localStorage` (`homebase:session:v2`) |
| การตั้งค่า (ธีม/เลย์เอาต์/โฟลเดอร์เก็บโน้ต/ซูม/รายการซ่อน/ประวัติ) | localStorage ของแอป |

## คีย์ลัด

| คีย์ | การทำงาน |
|---|---|
| `Ctrl+N` | ไฟล์ใหม่ |
| `Ctrl+O` | เปิดไฟล์ |
| `Ctrl+S` | บันทึก (โน้ตบันทึกออโต้อยู่แล้ว — เป็นการ flush ทันที) |
| `Ctrl+Z` / `Ctrl+Y` | ย้อน / ทำซ้ำ (ใช้ได้แม้โฟกัสไม่อยู่ในตัว editor) |
| `Ctrl+Shift+T` | จัดบล็อกตารางรอบ cursor ให้เป็น GFM table ที่ถูกต้อง |
| `Ctrl+=` / `Ctrl+-` | ซูมเข้า / ซูมออก |
| `Ctrl+0` | รีเซ็ตซูม 100% |
| `Ctrl` + ลูกกลิ้งเมาส์ | ซูมเข้า/ออก |
| `/` (ต้นบรรทัด) | เปิดเมนู Slash Command |
| `Enter` ท้ายบรรทัด list | ต่อ list อัตโนมัติ (กดบนรายการว่าง = ออกจาก list) |
| `[]` + `Space` | สร้างเช็คบ็อกซ์ `- [ ]` |
| `Tab` / `Shift+Tab` (ในกริดตาราง โหมด Full) | ไปช่องถัดไป / ย้อนกลับ (ช่องสุดท้าย = เพิ่มแถวใหม่) |
| `Esc` (ในกริดตาราง) | ออกจากช่องที่กำลังแก้ |
