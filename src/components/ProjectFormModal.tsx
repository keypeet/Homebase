import { type FormEvent, type KeyboardEvent, useState } from 'react';
import { Folder, FolderOpen, FolderPlus, Trash2, X } from 'lucide-react';
import { apiPickFolder, formatErrorMessage, normalizeRepoPaths } from '../lib/api';

const EMPTY_FOLDERS: string[] = [];

interface ProjectFormModalProps {
  mode: 'create' | 'edit';
  initialName?: string;
  initialFolders?: string[];
  submitting?: boolean;
  onClose: () => void;
  onSubmit: (payload: { name: string; repoPaths: string[] }) => Promise<void> | void;
}

export function ProjectFormModal({
  mode,
  initialName = '',
  initialFolders = EMPTY_FOLDERS,
  submitting = false,
  onClose,
  onSubmit
}: ProjectFormModalProps) {
  const [name, setName] = useState(initialName);
  const [folders, setFolders] = useState<string[]>(() => normalizeRepoPaths(initialFolders));
  const [folderInput, setFolderInput] = useState('');
  const [pickingFolder, setPickingFolder] = useState(false);
  const [pickerError, setPickerError] = useState('');

  const handleClose = () => {
    if (submitting || pickingFolder) return;
    onClose();
  };

  const handlePickFolder = async () => {
    if (submitting || pickingFolder) return;
    setPickingFolder(true);
    setPickerError('');
    try {
      const initialPath = folderInput.trim() || folders[folders.length - 1] || null;
      const res = await apiPickFolder(initialPath);
      if (res.path) {
        setFolders((prev) => normalizeRepoPaths([...prev, res.path as string]));
      }
    } catch (err) {
      console.error('[ProjectFormModal] pick folder failed:', err);
      setPickerError(formatErrorMessage(err, 'เปิดหน้าต่างเลือกโฟลเดอร์ไม่สำเร็จ (พิมพ์ path เองได้)'));
    } finally {
      setPickingFolder(false);
    }
  };

  const handleAddFolder = () => {
    const trimmed = folderInput.trim();
    if (!trimmed) return;
    setFolders((prev) => normalizeRepoPaths([...prev, trimmed]));
    setFolderInput('');
  };

  const handleFolderKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      handleAddFolder();
    }
  };

  const handleRemoveFolder = (index: number) => {
    setFolders((prev) => prev.filter((_, idx) => idx !== index));
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName || submitting) return;
    const nextFolders = normalizeRepoPaths(
      folderInput.trim() ? [...folders, folderInput] : folders
    );
    void onSubmit({ name: trimmedName, repoPaths: nextFolders });
  };

  const titleText = mode === 'create' ? 'สร้างโปรเจคใหม่' : 'แก้ไขโปรเจค';
  const submitLabel =
    mode === 'create'
      ? submitting
        ? 'กำลังสร้าง…'
        : 'สร้างโปรเจค'
      : submitting
        ? 'กำลังบันทึก…'
        : 'บันทึกการแก้ไข';

  return (
    <div
      className="v5-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="project-form-modal-title"
      onMouseDown={handleClose}
      onKeyDown={(e) => {
        if (e.key === 'Escape') handleClose();
      }}
    >
      <form
        className="v5-modal"
        onMouseDown={(e) => e.stopPropagation()}
        onSubmit={handleFormSubmit}
      >
        <div className="settings-row">
          <h3 id="project-form-modal-title">{titleText}</h3>
          <button
            type="button"
            className="note-mini-icon-btn"
            onClick={handleClose}
            aria-label="ปิด"
          >
            <X size={16} />
          </button>
        </div>

        <div className="v5-field">
          <label htmlFor="project-form-name">ชื่อโปรเจค</label>
          <input
            id="project-form-name"
            className="settings-input"
            placeholder="เช่น Self_development, งานประจำ"
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoFocus
            required
          />
        </div>

        <div className="v5-field">
          <div className="settings-row">
            <label htmlFor="project-folder-input">
              โฟลเดอร์ที่เชื่อมไว้ (ไม่บังคับ — เพิ่มได้หลายโฟลเดอร์)
            </label>
            <span className="muted" style={{ fontSize: 12 }}>
              {folders.length > 0 ? `เชื่อมไว้ ${folders.length} โฟลเดอร์` : 'ยังไม่ได้เชื่อมโฟลเดอร์'}
            </span>
          </div>

          {folders.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {folders.map((folder, index) => (
                <div
                  key={folder}
                  className="settings-row"
                  style={{
                    padding: '6px 10px',
                    borderRadius: 'var(--r)',
                    border: '1px solid var(--rule)',
                    background: 'var(--surface-2)',
                    gap: 8
                  }}
                >
                  <span
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      minWidth: 0,
                      flex: 1,
                      fontSize: 12.5,
                      wordBreak: 'break-all'
                    }}
                  >
                    <Folder size={13} style={{ flexShrink: 0 }} />
                    <code>{folder}</code>
                  </span>
                  <button
                    type="button"
                    className="note-mini-icon-btn"
                    title={`ลบโฟลเดอร์ ${folder}`}
                    aria-label={`ลบโฟลเดอร์ ${folder}`}
                    disabled={submitting}
                    onClick={() => handleRemoveFolder(index)}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="settings-row" style={{ gap: 8 }}>
            <input
              id="project-folder-input"
              className="settings-input"
              style={{ flex: 1 }}
              placeholder="เว้นว่างได้ เช่น C:\dev\my-project"
              value={folderInput}
              onChange={(e) => setFolderInput(e.target.value)}
              onKeyDown={handleFolderKeyDown}
            />
            <button
              type="button"
              className="v5-btn"
              disabled={pickingFolder || submitting}
              onClick={() => void handlePickFolder()}
            >
              <FolderOpen size={14} /> {pickingFolder ? 'กำลังเปิด…' : 'เลือกโฟลเดอร์…'}
            </button>
            <button
              type="button"
              className="v5-btn"
              disabled={!folderInput.trim() || submitting || pickingFolder}
              onClick={handleAddFolder}
            >
              <FolderPlus size={14} /> เพิ่มโฟลเดอร์
            </button>
          </div>

          {pickerError && (
            <span style={{ color: 'var(--danger, #e11d48)', fontSize: 12 }}>{pickerError}</span>
          )}
        </div>

        <div className="settings-row" style={{ justifyContent: 'flex-end' }}>
          <button
            type="button"
            className="v5-btn"
            onClick={handleClose}
            disabled={submitting || pickingFolder}
          >
            ยกเลิก
          </button>
          <button
            type="submit"
            className="v5-btn primary"
            disabled={!name.trim() || submitting || pickingFolder}
          >
            {submitLabel}
          </button>
        </div>
      </form>
    </div>
  );
}
