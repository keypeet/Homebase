import { type FormEvent, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  FolderKanban,
  FolderPlus,
  Layers,
  Moon,
  Pencil,
  Search,
  Settings,
  Sun,
  X
} from 'lucide-react';
import { flushNoteWrites } from '../lib/noteService';
import { useDocStore } from '../store/docStore';
import { useNotesStore } from '../store/notesStore';
import { useSettingsStore } from '../store/settingsStore';
import type { AppSection, ThemeMode } from '../types';

interface ProjectRailProps {
  section: AppSection;
  onSelectSection: (section: AppSection) => void;
  onOpenSearch: () => void;
  onNotice: (message: string) => void;
}

function themeLabel(theme: ThemeMode): string {
  if (theme === 'dark') return 'มืด';
  if (theme === 'light') return 'สว่าง';
  return 'ตามเครื่อง';
}

export function ProjectRail({ section, onSelectSection, onOpenSearch, onNotice }: ProjectRailProps) {
  const {
    projects,
    generalNotes,
    activeScope,
    setActiveScope,
    addProject,
    editProject,
    toggleProjectHidden
  } = useNotesStore();
  const { theme, setTheme } = useSettingsStore();
  const [hiddenOpen, setHiddenOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [newProjectName, setNewProjectName] = useState('');
  const [newProjectRepo, setNewProjectRepo] = useState('');
  const [creatingProject, setCreatingProject] = useState(false);

  const visibleProjects = projects.filter((p) => !p.hidden);
  const hiddenProjects = projects.filter((p) => p.hidden);
  const totalNotes =
    generalNotes.length + visibleProjects.reduce((sum, p) => sum + p.notes.length, 0);

  const isOverview = section !== 'settings' && (activeScope === 'all' || activeScope === 'general');

  const handleSelectOverview = () => {
    if (activeScope !== 'all' && activeScope !== 'general') {
      setActiveScope('all');
    }
    if (section === 'settings') onSelectSection('notes');
  };

  const handleSelectProject = (slug: string) => {
    setActiveScope(`project:${slug}`);
    if (section === 'settings') onSelectSection('notes');
  };

  const handleAddProject = () => {
    setNewProjectName('');
    setNewProjectRepo('');
    setCreateOpen(true);
  };

  const closeCreateModal = () => {
    if (creatingProject) return;
    setCreateOpen(false);
  };

  const handleCreateProjectSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmedName = newProjectName.trim();
    if (!trimmedName || creatingProject) return;
    setCreatingProject(true);
    try {
      const created = await addProject(trimmedName, newProjectRepo.trim() || null);
      if (created) {
        setCreateOpen(false);
        setNewProjectName('');
        setNewProjectRepo('');
        onNotice(`สร้าง "${created.name}" แล้ว`);
        if (section === 'settings') onSelectSection('notes');
      } else {
        onNotice('สร้างโปรเจคไม่สำเร็จ (อาจมีชื่อซ้ำ)');
      }
    } finally {
      setCreatingProject(false);
    }
  };

  const handleRenameProject = async (slug: string, currentName: string) => {
    const raw = window.prompt('เปลี่ยนชื่อโปรเจค:', currentName);
    const nextName = raw?.trim();
    if (!nextName || nextName === currentName) return;
    try {
      await flushNoteWrites();
      const updated = await editProject(slug, { name: nextName });
      if (!updated) {
        onNotice('เปลี่ยนชื่อโปรเจคไม่สำเร็จ (อาจมีชื่อซ้ำ)');
        return;
      }
      useDocStore.getState().syncProjectSlug(slug, updated.slug);
      onNotice(`เปลี่ยนชื่อโปรเจคเป็น "${updated.name}" แล้ว`);
    } catch {
      onNotice('เปลี่ยนชื่อโปรเจคไม่สำเร็จ (อาจมีชื่อซ้ำ)');
    }
  };

  const cycleTheme = () => {
    const next: ThemeMode = theme === 'system' ? 'light' : theme === 'light' ? 'dark' : 'system';
    setTheme(next);
  };

  return (
    <aside className="project-rail" aria-label="ขอบเขตและโปรเจค">
      <div className="rail-brand">
        <span className="rail-brand-mark">H</span>
        <span className="rail-brand-title">Homebase</span>
      </div>

      <button
        type="button"
        className={`rail-nav-btn ${isOverview ? 'active' : ''}`}
        onClick={handleSelectOverview}
      >
        <span className="rail-nav-left">
          <Layers size={16} />
          <span className="rail-nav-label">ภาพรวม</span>
        </span>
        <span className="rail-count">{totalNotes}</span>
      </button>

      <div className="rail-section-head">
        <span>รายการโปรเจค</span>
        <span className="tnum">{visibleProjects.length}</span>
      </div>

      <div className="rail-scroll">
        {visibleProjects.map((project) => {
          const active = section !== 'settings' && activeScope === `project:${project.slug}`;
          return (
            <div key={project.slug} className="rail-project-row">
              <button
                type="button"
                className={`rail-nav-btn ${active ? 'active' : ''}`}
                onClick={() => handleSelectProject(project.slug)}
              >
                <span className="rail-nav-left">
                  <FolderKanban size={15} />
                  <span className="rail-nav-label">{project.name}</span>
                </span>
                <span className="rail-count">{project.notes.length}</span>
              </button>
              <button
                type="button"
                className="rail-hide-btn"
                title={`เปลี่ยนชื่อ ${project.name}`}
                aria-label={`เปลี่ยนชื่อ ${project.name}`}
                onClick={() => void handleRenameProject(project.slug, project.name)}
              >
                <Pencil size={13} />
              </button>
              <button
                type="button"
                className="rail-hide-btn"
                title={`ซ่อน ${project.name}`}
                aria-label={`ซ่อน ${project.name}`}
                onClick={() => {
                  void toggleProjectHidden(project.slug, true);
                  onNotice(`ซ่อน ${project.name} แล้ว`);
                }}
              >
                <EyeOff size={13} />
              </button>
            </div>
          );
        })}

        {hiddenProjects.length > 0 && (
          <div style={{ marginTop: 6 }}>
            <button
              type="button"
              className="rail-hidden-toggle"
              onClick={() => setHiddenOpen((v) => !v)}
            >
              <span>โปรเจคที่ซ่อนไว้ ({hiddenProjects.length})</span>
              {hiddenOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
            </button>
            {hiddenOpen &&
              hiddenProjects.map((project) => (
                <div key={project.slug} className="rail-project-row">
                  <button
                    type="button"
                    className="rail-nav-btn"
                    onClick={() => {
                      void toggleProjectHidden(project.slug, false);
                      handleSelectProject(project.slug);
                      onNotice(`เปิดแสดง ${project.name} แล้ว`);
                    }}
                  >
                    <span className="rail-nav-left">
                      <Eye size={14} />
                      <span className="rail-nav-label">{project.name}</span>
                    </span>
                    <span className="rail-count">{project.notes.length}</span>
                  </button>
                </div>
              ))}
          </div>
        )}
      </div>

      <button type="button" className="rail-add-btn" onClick={handleAddProject}>
        <FolderPlus size={15} />
        <span>+ สร้างโปรเจค</span>
      </button>

      <div className="rail-footer">
        <button type="button" className="rail-nav-btn" onClick={onOpenSearch}>
          <span className="rail-nav-left">
            <Search size={15} />
            <span className="rail-nav-label">ค้นหาด่วน</span>
          </span>
          <span className="kbd">Ctrl+K</span>
        </button>

        <button
          type="button"
          className={`rail-nav-btn ${section === 'settings' ? 'active' : ''}`}
          onClick={() => onSelectSection(section === 'settings' ? 'notes' : 'settings')}
        >
          <span className="rail-nav-left">
            <Settings size={15} />
            <span className="rail-nav-label">ตั้งค่า</span>
          </span>
        </button>

        <button type="button" className="rail-nav-btn" onClick={cycleTheme}>
          <span className="rail-nav-left">
            {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            <span className="rail-nav-label">โหมด: {themeLabel(theme)}</span>
          </span>
        </button>
      </div>

      {createOpen && (
        <div
          className="v5-modal-backdrop"
          onMouseDown={closeCreateModal}
          onKeyDown={(e) => {
            if (e.key === 'Escape') closeCreateModal();
          }}
        >
          <form
            className="v5-modal"
            onMouseDown={(e) => e.stopPropagation()}
            onSubmit={(e) => void handleCreateProjectSubmit(e)}
          >
            <div className="settings-row">
              <h3>สร้างโปรเจคใหม่</h3>
              <button
                type="button"
                className="note-mini-icon-btn"
                onClick={closeCreateModal}
                aria-label="ปิด"
              >
                <X size={16} />
              </button>
            </div>

            <div className="v5-field">
              <label htmlFor="create-project-name">ชื่อโปรเจค</label>
              <input
                id="create-project-name"
                className="settings-input"
                placeholder="เช่น Self_development, งานประจำ"
                value={newProjectName}
                onChange={(e) => setNewProjectName(e.target.value)}
                autoFocus
                required
              />
            </div>

            <div className="v5-field">
              <label htmlFor="create-project-repo">ผูกกับโฟลเดอร์โค้ด/งานเดิม (ไม่บังคับ)</label>
              <input
                id="create-project-repo"
                className="settings-input"
                placeholder="เว้นว่างได้ เช่น C:\dev\my-project"
                value={newProjectRepo}
                onChange={(e) => setNewProjectRepo(e.target.value)}
              />
            </div>

            <div className="settings-row" style={{ justifyContent: 'flex-end' }}>
              <button
                type="button"
                className="v5-btn"
                onClick={closeCreateModal}
                disabled={creatingProject}
              >
                ยกเลิก
              </button>
              <button
                type="submit"
                className="v5-btn primary"
                disabled={!newProjectName.trim() || creatingProject}
              >
                {creatingProject ? 'กำลังสร้าง…' : 'สร้างโปรเจค'}
              </button>
            </div>
          </form>
        </div>
      )}
    </aside>
  );
}
