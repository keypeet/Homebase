import { Archive, Columns2, PanelLeft, Sparkles } from 'lucide-react';
import { useNotesStore } from '../store/notesStore';
import type { AppSection } from '../types';

interface TopNavBarProps {
  section: AppSection;
  onSelectSection: (section: AppSection) => void;
  railCollapsed: boolean;
  onToggleRail: () => void;
  listCollapsed: boolean;
  onToggleList: () => void;
  onOpenClosedHistory: () => void;
  onOpenAssistant: () => void;
}

const SECTION_TABS: Array<{ id: Exclude<AppSection, 'settings'>; label: string }> = [
  { id: 'insights', label: 'Insights' },
  { id: 'notes', label: 'Notes' },
  { id: 'meetings', label: 'Meetings' },
  { id: 'knowledge', label: 'Knowledge' }
];

export function TopNavBar({
  section,
  onSelectSection,
  railCollapsed,
  onToggleRail,
  listCollapsed,
  onToggleList,
  onOpenClosedHistory,
  onOpenAssistant
}: TopNavBarProps) {
  const { activeScope, setActiveScope, projects } = useNotesStore();

  let scopeTitle = 'ภาพรวม';
  if (section === 'settings') {
    scopeTitle = 'ตั้งค่า';
  } else if (activeScope === 'general') {
    scopeTitle = 'ทั่วไป';
  } else if (activeScope.startsWith('project:')) {
    const slug = activeScope.slice('project:'.length);
    scopeTitle = projects.find((p) => p.slug === slug)?.name ?? slug;
  }

  const isOverviewScope = activeScope === 'all' || activeScope === 'general';

  return (
    <header className="v5-topbar">
      <div className="v5-scope-head">
        <button
          type="button"
          className={`v5-icon-btn ${!railCollapsed ? 'active' : ''}`}
          title="ซ่อน/แสดงแถบโปรเจค (Ctrl+\)"
          aria-label="ซ่อน/แสดงแถบโปรเจค"
          onClick={onToggleRail}
        >
          <PanelLeft size={15} />
        </button>
        {section === 'notes' && (
          <button
            type="button"
            className={`v5-icon-btn ${!listCollapsed ? 'active' : ''}`}
            title="ซ่อน/แสดงรายการโน้ต"
            aria-label="ซ่อน/แสดงรายการโน้ต"
            onClick={onToggleList}
          >
            <Columns2 size={15} />
          </button>
        )}
        <h1 className="v5-scope-title">{scopeTitle}</h1>
        {section !== 'settings' && section !== 'notes' && isOverviewScope && (
          <div className="v5-pill-switch v5-scope-switch" role="group" aria-label="สลับโหมดภาพรวม">
            <button
              type="button"
              className={activeScope === 'all' ? 'active' : ''}
              onClick={() => setActiveScope('all')}
            >
              ทุกโปรเจค
            </button>
            <button
              type="button"
              className={activeScope === 'general' ? 'active' : ''}
              onClick={() => setActiveScope('general')}
            >
              ทั่วไป
            </button>
          </div>
        )}
      </div>

      <nav className="v5-tabs-nav" aria-label="หมวดงาน">
        {SECTION_TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            className={section === tab.id ? 'active' : ''}
            onClick={() => onSelectSection(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      <div className="v5-topbar-actions">
        <button
          type="button"
          className="v5-btn v5-assistant-btn"
          title="ผู้ช่วย AI ส่วนตัว"
          onClick={onOpenAssistant}
        >
          <Sparkles size={14} />
          <span className="v5-btn-label">ผู้ช่วย AI</span>
        </button>
        <button
          type="button"
          className="v5-icon-btn"
          title="ประวัติที่ปิดแล้ว"
          aria-label="ประวัติที่ปิดแล้ว"
          onClick={onOpenClosedHistory}
        >
          <Archive size={15} />
        </button>
      </div>
    </header>
  );
}
