import { Download, FileText, FolderOpen, MoreHorizontal, Plus, Save, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { normalizeNoteScope, resolveTabScope, useDocStore } from '../store/docStore';
import { useNotesStore } from '../store/notesStore';

interface TabBarProps {
  onNewTab: () => void;
  onOpenExternal: () => void;
  onSaveAll: () => void;
  onExport: (ext: 'md' | 'txt') => void;
}

export function TabBar({ onNewTab, onOpenExternal, onSaveAll, onExport }: TabBarProps) {
  const { tabs, activeTabId, setActiveTab, closeTab, closeOtherTabs, closeTabsToRight } = useDocStore();
  const activeScope = useNotesStore((s) => s.activeScope);
  const currentScope = normalizeNoteScope(activeScope);
  const visibleTabs = tabs.filter((tab) => resolveTabScope(tab) === currentScope);
  const [contextMenu, setContextMenu] = useState<{ tabId: string; x: number; y: number } | null>(null);
  const [actionsOpen, setActionsOpen] = useState(false);

  useEffect(() => {
    if (!contextMenu && !actionsOpen) return;
    const dismiss = () => {
      setContextMenu(null);
      setActionsOpen(false);
    };
    window.addEventListener('mousedown', dismiss);
    return () => window.removeEventListener('mousedown', dismiss);
  }, [contextMenu, actionsOpen]);

  return (
    <header className="tabbar">
      <div className="tabs-strip" role="tablist">
        {visibleTabs.map((tab) => {
          const active = tab.id === activeTabId;
          return (
            <div
              key={tab.id}
              role="tab"
              aria-selected={active}
              className={`tab-item ${active ? 'active' : ''} ${tab.scratchId ? 'is-scratch' : ''}`}
              title={tab.projectSlug ? `${tab.projectSlug} / ${tab.title}` : tab.title}
              onClick={() => setActiveTab(tab.id)}
              onAuxClick={(e) => {
                if (e.button === 1) {
                  e.preventDefault();
                  closeTab(tab.id);
                }
              }}
              onContextMenu={(e) => {
                e.preventDefault();
                setContextMenu({ tabId: tab.id, x: e.clientX, y: e.clientY });
              }}
            >
              <FileText size={13} className="tab-icon" />
              <span className="tab-title">{tab.title}</span>
              {tab.dirty && <span className="tab-dirty" title="ยังไม่ได้บันทึก" />}
              <button
                type="button"
                className="tab-close"
                aria-label={`ปิด ${tab.title}`}
                title="ปิดแท็บนี้ (ไม่ลบไฟล์) (Ctrl+W)"
                onClick={(e) => {
                  e.stopPropagation();
                  closeTab(tab.id);
                }}
              >
                <X size={12} />
              </button>
            </div>
          );
        })}

        <button
          type="button"
          className="tab-add"
          title="โน้ตใหม่ในโปรเจคที่เลือก (Ctrl+N)"
          aria-label="สร้างแท็บโน้ตใหม่"
          onClick={onNewTab}
        >
          <Plus size={15} />
        </button>
      </div>

      <div className="tabbar-actions" onMouseDown={(e) => e.stopPropagation()}>
        <button
          type="button"
          className={`top-mini-btn ${actionsOpen ? 'active' : ''}`}
          title="เปิดไฟล์ / บันทึก / ส่งออก"
          aria-label="เมนูไฟล์และส่งออก"
          onClick={() => setActionsOpen((v) => !v)}
        >
          <MoreHorizontal size={15} />
        </button>

        {actionsOpen && (
          <div className="tab-actions-menu">
            <button
              type="button"
              onClick={() => {
                setActionsOpen(false);
                onOpenExternal();
              }}
            >
              <FolderOpen size={14} /> เปิดไฟล์จากเครื่อง (Ctrl+O)
            </button>
            <button
              type="button"
              onClick={() => {
                setActionsOpen(false);
                onSaveAll();
              }}
            >
              <Save size={14} /> บันทึกทุกแท็บ (Ctrl+Shift+S)
            </button>
            <button
              type="button"
              onClick={() => {
                setActionsOpen(false);
                onExport('md');
              }}
            >
              <Download size={14} /> ส่งออก .md (ฝังรูป)
            </button>
            <button
              type="button"
              onClick={() => {
                setActionsOpen(false);
                onExport('txt');
              }}
            >
              <FileText size={14} /> ส่งออก .txt
            </button>
          </div>
        )}
      </div>

      {contextMenu && (
        <div
          className="tab-context-menu"
          style={{ left: contextMenu.x, top: contextMenu.y }}
          onMouseDown={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            onClick={() => {
              closeTab(contextMenu.tabId);
              setContextMenu(null);
            }}
          >
            ปิดแท็บนี้
          </button>
          <button
            type="button"
            onClick={() => {
              closeOtherTabs(contextMenu.tabId);
              setContextMenu(null);
            }}
          >
            ปิดแท็บอื่นทั้งหมด
          </button>
          <button
            type="button"
            onClick={() => {
              closeTabsToRight(contextMenu.tabId);
              setContextMenu(null);
            }}
          >
            ปิดแท็บทางขวา
          </button>
        </div>
      )}
    </header>
  );
}
