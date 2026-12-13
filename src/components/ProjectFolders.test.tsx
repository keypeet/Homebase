import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '../lib/api';
import { ProjectRail } from './ProjectRail';
import { SettingsView } from './SettingsView';
import { useNotesStore } from '../store/notesStore';

describe('Project multi-folder modals and SettingsView summary', () => {
  const addProjectSpy = vi.fn();
  const editProjectSpy = vi.fn();

  beforeEach(() => {
    cleanup();
    addProjectSpy.mockReset();
    editProjectSpy.mockReset();

    useNotesStore.setState({
      activeScope: 'all',
      dataRoot: 'C:\\Users\\KeyPe\\HomebaseData',
      generalNotes: [],
      scratches: [],
      projects: [
        {
          slug: 'Homebase',
          name: 'Homebase',
          path: 'projects/Homebase',
          createdAt: 100,
          repoPath: 'C:\\dev\\personal\\Homebase',
          repoPaths: ['C:\\dev\\personal\\Homebase', 'C:\\dev\\personal\\Homebase-docs'],
          glossary: [],
          hidden: false,
          notes: [
            {
              name: 'Spec',
              path: 'projects/Homebase/notes/Spec.md',
              projectSlug: 'Homebase',
              scope: 'project:Homebase',
              createdAt: 100,
              updatedAt: 200
            }
          ]
        },
        {
          slug: 'ArchiveProj',
          name: 'ArchiveProj',
          path: 'projects/ArchiveProj',
          createdAt: 90,
          repoPath: null,
          repoPaths: [],
          glossary: [],
          hidden: true,
          notes: []
        }
      ],
      addProject: addProjectSpy,
      editProject: editProjectSpy
    });
  });

  it('ProjectRail create modal merges added folders and pending input on submit', async () => {
    addProjectSpy.mockResolvedValue({
      slug: 'NewProj',
      name: 'NewProj',
      path: 'projects/NewProj',
      createdAt: 300,
      repoPath: 'C:\\dev\\one',
      repoPaths: ['C:\\dev\\one', 'C:\\dev\\two'],
      glossary: [],
      hidden: false,
      notes: []
    });

    const onNotice = vi.fn();
    render(
      <ProjectRail
        section="notes"
        onSelectSection={vi.fn()}
        onOpenSearch={vi.fn()}
        onNotice={onNotice}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /\+ สร้างโปรเจค/i }));

    fireEvent.change(screen.getByLabelText('ชื่อโปรเจค'), {
      target: { value: 'NewProj' }
    });

    const folderInput = screen.getByPlaceholderText(/C:\\dev\\my-project/i);
    fireEvent.change(folderInput, { target: { value: 'C:\\dev\\one' } });
    fireEvent.click(screen.getByRole('button', { name: /เพิ่มโฟลเดอร์/i }));

    // Leave second folder typed in input without clicking + เพิ่มโฟลเดอร์
    fireEvent.change(folderInput, { target: { value: 'C:\\dev\\two' } });
    fireEvent.click(screen.getByRole('button', { name: 'สร้างโปรเจค' }));

    await waitFor(() => {
      expect(addProjectSpy).toHaveBeenCalledWith('NewProj', ['C:\\dev\\one', 'C:\\dev\\two']);
    });
    expect(onNotice).toHaveBeenCalledWith('สร้าง "NewProj" แล้ว');
  });

  it('ProjectRail edit modal pre-populates folders and submits updated name and folders', async () => {
    editProjectSpy.mockResolvedValue({
      slug: 'Homebase Pro',
      name: 'Homebase Pro',
      path: 'projects/Homebase Pro',
      createdAt: 100,
      repoPath: 'C:\\dev\\personal\\Homebase-docs',
      repoPaths: ['C:\\dev\\personal\\Homebase-docs', 'D:\\extra'],
      glossary: [],
      hidden: false,
      notes: []
    });

    const onNotice = vi.fn();
    render(
      <ProjectRail
        section="notes"
        onSelectSection={vi.fn()}
        onOpenSearch={vi.fn()}
        onNotice={onNotice}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: 'แก้ไขโปรเจค Homebase' }));

    expect((screen.getByLabelText('ชื่อโปรเจค') as HTMLInputElement).value).toBe('Homebase');
    expect(screen.getByText('C:\\dev\\personal\\Homebase')).toBeTruthy();
    expect(screen.getByText('C:\\dev\\personal\\Homebase-docs')).toBeTruthy();
    expect(screen.getByText('เชื่อมไว้ 2 โฟลเดอร์')).toBeTruthy();

    fireEvent.click(
      screen.getByRole('button', { name: 'ลบโฟลเดอร์ C:\\dev\\personal\\Homebase' })
    );
    expect(screen.getByText('เชื่อมไว้ 1 โฟลเดอร์')).toBeTruthy();

    const folderInput = screen.getByPlaceholderText(/C:\\dev\\my-project/i);
    fireEvent.change(folderInput, { target: { value: 'D:\\extra' } });
    fireEvent.keyDown(folderInput, { key: 'Enter' });

    fireEvent.change(screen.getByLabelText('ชื่อโปรเจค'), {
      target: { value: 'Homebase Pro' }
    });
    fireEvent.click(screen.getByRole('button', { name: 'บันทึกการแก้ไข' }));

    await waitFor(() => {
      expect(editProjectSpy).toHaveBeenCalledWith('Homebase', {
        name: 'Homebase Pro',
        repoPaths: ['C:\\dev\\personal\\Homebase-docs', 'D:\\extra']
      });
    });
    expect(onNotice).toHaveBeenCalledWith('บันทึกการแก้ไข "Homebase Pro" แล้ว');
  });

  it('SettingsView storage tab shows project/folder counts and allows editing project folders', async () => {
    editProjectSpy.mockResolvedValue({
      slug: 'Homebase',
      name: 'Homebase',
      path: 'projects/Homebase',
      createdAt: 100,
      repoPath: null,
      repoPaths: [],
      glossary: [],
      hidden: false,
      notes: []
    });

    const onNotice = vi.fn();
    render(<SettingsView onNotice={onNotice} />);

    fireEvent.click(screen.getByRole('tab', { name: 'ที่เก็บและโน้ต' }));

    expect(screen.getByText('โปรเจคและโฟลเดอร์ที่เชื่อมไว้')).toBeTruthy();
    expect(screen.getByText(/ทั้งหมด 2 โปรเจค/)).toBeTruthy();
    expect(screen.getByText(/ซ่อนอยู่ 1/)).toBeTruthy();
    expect(screen.getByText(/เชื่อมโฟลเดอร์ทั้งหมด 2 โฟลเดอร์/)).toBeTruthy();
    expect(screen.getByText('2 โฟลเดอร์ · 1 โน้ต')).toBeTruthy();
    expect(screen.getByText('0 โฟลเดอร์ · 0 โน้ต')).toBeTruthy();
    expect(screen.getByText('ยังไม่ได้เชื่อมโฟลเดอร์')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'แก้ไขโปรเจค Homebase' }));
    fireEvent.click(
      screen.getByRole('button', { name: 'ลบโฟลเดอร์ C:\\dev\\personal\\Homebase' })
    );
    fireEvent.click(
      screen.getByRole('button', { name: 'ลบโฟลเดอร์ C:\\dev\\personal\\Homebase-docs' })
    );
    fireEvent.click(screen.getByRole('button', { name: 'บันทึกการแก้ไข' }));

    await waitFor(() => {
      expect(editProjectSpy).toHaveBeenCalledWith('Homebase', {
        name: 'Homebase',
        repoPaths: []
      });
    });
  });

  it('ProjectRail create modal supports picking a folder path without typing', async () => {
    const pickSpy = vi
      .spyOn(api, 'apiPickFolder')
      .mockResolvedValue({ path: 'C:\\dev\\picked-from-dialog', cancelled: false });
    addProjectSpy.mockResolvedValue({
      slug: 'PickedProj',
      name: 'PickedProj',
      path: 'projects/PickedProj',
      createdAt: 300,
      repoPath: 'C:\\dev\\picked-from-dialog',
      repoPaths: ['C:\\dev\\picked-from-dialog'],
      glossary: [],
      hidden: false,
      notes: []
    });

    try {
      render(
        <ProjectRail
          section="notes"
          onSelectSection={vi.fn()}
          onOpenSearch={vi.fn()}
          onNotice={vi.fn()}
        />
      );

      fireEvent.click(screen.getByRole('button', { name: /\+ สร้างโปรเจค/i }));
      fireEvent.change(screen.getByLabelText('ชื่อโปรเจค'), {
        target: { value: 'PickedProj' }
      });

      fireEvent.click(screen.getByRole('button', { name: /เลือกโฟลเดอร์…/i }));

      await waitFor(() => {
        expect(screen.getByText('C:\\dev\\picked-from-dialog')).toBeTruthy();
      });
      expect(pickSpy).toHaveBeenCalledTimes(1);

      fireEvent.click(screen.getByRole('button', { name: 'สร้างโปรเจค' }));
      await waitFor(() => {
        expect(addProjectSpy).toHaveBeenCalledWith('PickedProj', ['C:\\dev\\picked-from-dialog']);
      });
    } finally {
      pickSpy.mockRestore();
    }
  });
});
