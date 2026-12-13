import { useEffect, useMemo, useState } from 'react';
import { ArrowRightCircle, Copy, FilePlus2, FileText, Pencil, Search, StickyNote, Trash2, X } from 'lucide-react';
import type { NoteMeta, ScratchMeta } from '../lib/api';
import { apiReadScratch } from '../lib/api';
import { useDocStore } from '../store/docStore';
import { useNotesStore } from '../store/notesStore';
import type { CloseReasonTarget } from './CloseReasonModal';

interface NotesListCardProps {
  onOpenNote: (note: NoteMeta) => void;
  onOpenScratch: (scratch: ScratchMeta) => void;
  onNewNote: () => void;
  onNewScratch: () => void;
  onQuickDeleteNote: (note: NoteMeta) => void;
  onQuickDeleteScratch: (scratch: ScratchMeta) => void;
  onRenameNote: (note: NoteMeta, nextTitle: string) => void;
  onRequestClose: (target: CloseReasonTarget) => void;
  onNotice: (message: string) => void;
}

export function NotesListCard({
  onOpenNote,
  onOpenScratch,
  onNewNote,
  onNewScratch,
  onQuickDeleteNote,
  onQuickDeleteScratch,
  onRenameNote,
  onRequestClose,
  onNotice
}: NotesListCardProps) {
  const { projects, generalNotes, scratches, activeScope, promoteScratch } = useNotesStore();
  const activeNotePath = useDocStore((s) => s.notePath);
  const activeScratchId = useDocStore((s) => s.scratchId);
  const [listMode, setListMode] = useState<'notes' | 'scratches'>('notes');
  const [searchQuery, setSearchQuery] = useState('');

  useEffect(() => {
    if (activeScratchId) {
      setListMode('scratches');
    } else if (activeNotePath) {
      setListMode('notes');
    }
  }, [activeNotePath, activeScratchId]);

  const scopedNotes = useMemo(() => {
    let list: NoteMeta[] = [];
    if (activeScope === 'general' || activeScope === 'all') {
      list = generalNotes;
    } else if (activeScope.startsWith('project:')) {
      const slug = activeScope.slice('project:'.length);
      list = projects.find((p) => p.slug === slug)?.notes ?? [];
    }
    const q = searchQuery.trim().toLowerCase();
    const filtered = q
      ? list.filter(
          (n) =>
            n.name.toLowerCase().includes(q) ||
            (n.projectSlug || '').toLowerCase().includes(q)
        )
      : list;
    return [...filtered].sort((a, b) => b.updatedAt - a.updatedAt);
  }, [projects, generalNotes, activeScope, searchQuery]);

  const targetScratchScope =
    activeScope === 'all' || activeScope === 'general' ? 'general' : activeScope;

  const scopedScratches = useMemo(() => {
    return scratches.filter((s) => (s.scope || 'general') === targetScratchScope);
  }, [scratches, targetScratchScope]);

  const filteredScratches = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return scopedScratches;
    return scopedScratches.filter((s) => s.title.toLowerCase().includes(q));
  }, [scopedScratches, searchQuery]);

  const targetPromoteScope = activeScope === 'all' ? 'general' : activeScope;

  return (
    <aside className="notes-list-card" aria-label="รายการโน้ตและกระดาษร่าง">
      <div className="notes-list-head">
        <div className="v5-pill-switch" role="tablist" aria-label="ประเภทโน้ต">
          <button
            type="button"
            role="tab"
            aria-selected={listMode === 'notes'}
            className={listMode === 'notes' ? 'active' : ''}
            onClick={() => setListMode('notes')}
          >
            โน้ตจริง ({scopedNotes.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={listMode === 'scratches'}
            className={listMode === 'scratches' ? 'active' : ''}
            onClick={() => setListMode('scratches')}
          >
            ร่าง ({scopedScratches.length})
          </button>
        </div>
      </div>

      <div className="notes-list-actions">
        <button type="button" className="v5-btn primary" onClick={onNewNote}>
          <FilePlus2 size={13} /> โน้ตใหม่
        </button>
        <button type="button" className="v5-btn scratch" onClick={onNewScratch}>
          <StickyNote size={13} /> ร่างใหม่
        </button>
      </div>

      <div className="notes-search-box">
        <Search size={14} className="muted" />
        <input
          id="noteListSearch"
          type="search"
          placeholder={listMode === 'notes' ? 'กรองชื่อโน้ต…' : 'กรองชื่อร่าง…'}
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
        />
      </div>

      <div className="notes-list-items">
        {listMode === 'notes' ? (
          scopedNotes.length === 0 ? (
            <p className="muted" style={{ fontSize: 13, padding: '12px 6px', margin: 0 }}>
              {searchQuery ? 'ไม่พบโน้ตที่ตรงกัน' : 'ยังไม่มีโน้ตในขอบเขตนี้'}
            </p>
          ) : (
            scopedNotes.map((note) => {
              const active = activeNotePath === note.path;
              return (
                <div
                  key={note.path}
                  className={`note-card-item ${active ? 'active' : ''}`}
                  onClick={() => onOpenNote(note)}
                >
                  <div className="note-card-top">
                    <span className="note-card-title">
                      <FileText size={12} style={{ marginRight: 5, verticalAlign: '-1px' }} />
                      {note.name}
                    </span>
                    <div className="note-card-actions" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        className="note-mini-icon-btn"
                        title="เปลี่ยนชื่อโน้ต"
                        aria-label={`เปลี่ยนชื่อ ${note.name}`}
                        onClick={() => {
                          const raw = window.prompt('เปลี่ยนชื่อโน้ต:', note.name);
                          const next = raw?.trim();
                          if (next && next !== note.name) {
                            onRenameNote(note, next);
                          }
                        }}
                      >
                        <Pencil size={12} />
                      </button>
                      <button
                        type="button"
                        className="note-mini-icon-btn"
                        title="ปิดงานพร้อมระบุเหตุผล (เก็บประวัติ)"
                        onClick={() =>
                          onRequestClose({
                            itemType: 'note',
                            scope: note.scope || (note.projectSlug === '_general' ? 'general' : `project:${note.projectSlug}`),
                            title: note.name,
                            idOrPath: note.path,
                            snapshot: { title: note.name, path: note.path }
                          })
                        }
                      >
                        <Trash2 size={12} />
                      </button>
                      <button
                        type="button"
                        className="note-mini-icon-btn danger"
                        title="ลบทันที (ไม่ถามเหตุผล)"
                        onClick={() => onQuickDeleteNote(note)}
                      >
                        <X size={12} />
                      </button>
                    </div>
                  </div>
                  <div className="note-card-meta">
                    <span>{note.projectSlug === '_general' ? 'ทั่วไป' : note.projectSlug}</span>
                  </div>
                </div>
              );
            })
          )
        ) : filteredScratches.length === 0 ? (
          <p className="muted" style={{ fontSize: 13, padding: '12px 6px', margin: 0 }}>
            ยังไม่มีกระดาษร่าง — กด &quot;+ ร่างใหม่&quot; ด้านบนได้เลย
          </p>
        ) : (
          filteredScratches.map((sc) => {
            const active = activeScratchId === sc.id;
            return (
              <div
                key={sc.id}
                className={`note-card-item is-scratch ${active ? 'active' : ''}`}
                onClick={() => onOpenScratch(sc)}
              >
                <div className="note-card-top">
                  <span className="note-card-title">
                    <StickyNote size={12} style={{ marginRight: 5, verticalAlign: '-1px' }} />
                    {sc.title}
                  </span>
                  <div className="note-card-actions" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      className="note-mini-icon-btn"
                      title="คัดลอก Prompt ทั้งหมด"
                      onClick={() => {
                        void apiReadScratch(sc.id).then((doc) => {
                          void navigator.clipboard?.writeText(doc.content);
                          onNotice('คัดลอก Prompt แล้ว');
                        });
                      }}
                    >
                      <Copy size={12} />
                    </button>
                    <button
                      type="button"
                      className="note-mini-icon-btn"
                      title="เก็บเป็นโน้ตจริง"
                      onClick={() => {
                        void promoteScratch(sc.id, targetPromoteScope, sc.title).then((note) => {
                          if (note) {
                            onOpenNote(note);
                            onNotice('เก็บเป็นโน้ตจริงแล้ว');
                          }
                        });
                      }}
                    >
                      <ArrowRightCircle size={12} />
                    </button>
                    <button
                      type="button"
                      className="note-mini-icon-btn"
                      title="ปิดงานพร้อมระบุเหตุผล (เก็บประวัติ)"
                      onClick={() =>
                        onRequestClose({
                          itemType: 'scratch',
                          scope: sc.scope || targetScratchScope,
                          title: sc.title,
                          idOrPath: sc.id,
                          snapshot: { title: sc.title, id: sc.id }
                        })
                      }
                    >
                      <Trash2 size={12} />
                    </button>
                    <button
                      type="button"
                      className="note-mini-icon-btn danger"
                      title="ลบทันที (ไม่ถามเหตุผล)"
                      onClick={() => onQuickDeleteScratch(sc)}
                    >
                      <X size={12} />
                    </button>
                  </div>
                </div>
                <div className="note-card-meta">
                  <span>ชั่วคราว · ไม่เข้า AI Insights</span>
                </div>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
}
