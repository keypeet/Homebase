import { useState } from 'react';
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
  Sun
} from 'lucide-react';
import { formatErrorMessage, getProjectRepoPaths, type ProjectMeta } from '../lib/api';
import { flushNoteWrites } from '../lib/noteService';
import { useDocStore } from '../store/docStore';
import { useNotesStore } from '../store/notesStore';
import { useSettingsStore } from '../store/settingsStore';
import type { AppSection, ThemeMode } from '../types';
import { ProjectFormModal } from './ProjectFormModal';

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
  const [editingProject, setEditingProject] = useState<ProjectMeta | null>(null);
  const [savingProject, setSavingProject] = useState(false);

  const visibleProjects = projects.filter((p) => !p.hidden);
  const hiddenProjects = projects.filter((p) => p.hidden);
  const overviewNotesCount = generalNotes.length;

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
    setCreateOpen(true);
  };

  const handleCreateProjectSubmit = async ({
    name,
    repoPaths
  }: {
    name: string;
    repoPaths: string[];
  }) => {
    if (savingProject) return;
    setSavingProject(true);
    try {
      const created = await addProject(name, repoPaths);
      if (created) {
        setCreateOpen(false);
        onNotice(`สร้าง "${created.name}" แล้ว`);
        if (section === 'settings') onSelectSection('notes');
      } else {
        onNotice('สร้างโปรเจคไม่สำเร็จ (อาจมีชื่อซ้ำ)');
      }
    } catch (err) {
      console.error('[ProjectRail] create project failed:', err);
      onNotice(formatErrorMessage(err, 'สร้างโปรเจคไม่สำเร็จ (อาจมีชื่อซ้ำ)'));
    } finally {
      setSavingProject(false);
    }
  };

  const handleEditProjectSubmit = async ({
    name,
    repoPaths
  }: {
    name: string;
    repoPaths: string[];
  }) => {
    if (!editingProject || savingProject) return;
    setSavingProject(true);
    try {
      await flushNoteWrites();
      const updated = await editProject(editingProject.slug, { name, repoPaths });
      if (!updated) {
        onNotice('แก้ไขโปรเจคไม่สำเร็จ (อาจมีชื่อซ้ำ)');
        return;
      }
      useDocStore.getState().syncProjectSlug(editingProject.slug, updated.slug);
      setEditingProject(null);
      onNotice(`บันทึกการแก้ไข "${updated.name}" แล้ว`);
    } catch (err) {
      console.error('[ProjectRail] edit project failed:', err);
      onNotice(formatErrorMessage(err, 'แก้ไขโปรเจคไม่สำเร็จ (อาจมีชื่อซ้ำ)'));
    } finally {
      setSavingProject(false);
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
        <span className="rail-count">{overviewNotesCount}</span>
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
                title={`แก้ไขโปรเจค ${project.name}`}
                aria-label={`แก้ไขโปรเจค ${project.name}`}
                onClick={() => setEditingProject(project)}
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
        <ProjectFormModal
          mode="create"
          submitting={savingProject}
          onClose={() => setCreateOpen(false)}
          onSubmit={handleCreateProjectSubmit}
        />
      )}

      {editingProject && (
        <ProjectFormModal
          key={editingProject.slug}
          mode="edit"
          initialName={editingProject.name}
          initialFolders={getProjectRepoPaths(editingProject)}
          submitting={savingProject}
          onClose={() => setEditingProject(null)}
          onSubmit={handleEditProjectSubmit}
        />
      )}
    </aside>
  );
}
