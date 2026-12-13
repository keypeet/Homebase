import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { NotesListCard } from './NotesListCard';
import { TabBar } from './TabBar';
import { useDocStore } from '../store/docStore';
import { useNotesStore } from '../store/notesStore';

describe('Notes & TabBar scope isolation', () => {
  beforeEach(() => {
    cleanup();
    useDocStore.getState().newDocument();
    useNotesStore.setState({
      activeScope: 'all',
      generalNotes: [
        {
          name: 'General Note',
          path: 'general/notes/general-note.md',
          projectSlug: '_general',
          scope: 'general',
          createdAt: 100,
          updatedAt: 200
        }
      ],
      projects: [
        {
          slug: 'Aurora',
          name: 'Aurora - SMC',
          path: 'projects/Aurora',
          createdAt: 100,
          repoPath: null,
          glossary: [],
          hidden: false,
          notes: [
            {
              name: 'Aurora Note',
              path: 'projects/Aurora/notes/aurora-note.md',
              projectSlug: 'Aurora',
              scope: 'project:Aurora',
              createdAt: 100,
              updatedAt: 300
            }
          ]
        },
        {
          slug: 'Homebase',
          name: 'Homebase',
          path: 'projects/Homebase',
          createdAt: 100,
          repoPath: null,
          glossary: [],
          hidden: false,
          notes: [
            {
              name: 'Homebase Note',
              path: 'projects/Homebase/notes/homebase-note.md',
              projectSlug: 'Homebase',
              scope: 'project:Homebase',
              createdAt: 100,
              updatedAt: 400
            }
          ]
        }
      ],
      scratches: []
    });
  });

  it('NotesListCard shows only general notes in overview (all / general) and only project notes in project scope', () => {
    const props = {
      onOpenNote: vi.fn(),
      onOpenScratch: vi.fn(),
      onNewNote: vi.fn(),
      onNewScratch: vi.fn(),
      onQuickDeleteNote: vi.fn(),
      onQuickDeleteScratch: vi.fn(),
      onRenameNote: vi.fn(),
      onRequestClose: vi.fn(),
      onNotice: vi.fn()
    };

    const { rerender } = render(<NotesListCard {...props} />);
    expect(screen.getByText('General Note')).toBeTruthy();
    expect(screen.queryByText('Aurora Note')).toBeNull();
    expect(screen.queryByText('Homebase Note')).toBeNull();

    useNotesStore.setState({ activeScope: 'project:Aurora' });
    rerender(<NotesListCard {...props} />);
    expect(screen.getByText('Aurora Note')).toBeTruthy();
    expect(screen.queryByText('General Note')).toBeNull();
    expect(screen.queryByText('Homebase Note')).toBeNull();

    useNotesStore.setState({ activeScope: 'project:Homebase' });
    rerender(<NotesListCard {...props} />);
    expect(screen.getByText('Homebase Note')).toBeTruthy();
    expect(screen.queryByText('Aurora Note')).toBeNull();
    expect(screen.queryByText('General Note')).toBeNull();
  });

  it('TabBar renders only tabs belonging to the current activeScope', () => {
    const doc = useDocStore.getState();
    doc.openNoteTab(
      { path: 'general/notes/general-note.md', name: 'General Tab', projectSlug: '_general' },
      'G'
    );
    doc.openNoteTab(
      { path: 'projects/Aurora/notes/aurora-note.md', name: 'Aurora Tab', projectSlug: 'Aurora' },
      'A'
    );
    doc.openNoteTab(
      { path: 'projects/Homebase/notes/homebase-note.md', name: 'Homebase Tab', projectSlug: 'Homebase' },
      'H'
    );

    const props = {
      onNewTab: vi.fn(),
      onOpenExternal: vi.fn(),
      onSaveAll: vi.fn(),
      onExport: vi.fn()
    };

    useNotesStore.setState({ activeScope: 'all' });
    const { rerender } = render(<TabBar {...props} />);
    expect(screen.getByText('General Tab')).toBeTruthy();
    expect(screen.queryByText('Aurora Tab')).toBeNull();
    expect(screen.queryByText('Homebase Tab')).toBeNull();

    useNotesStore.setState({ activeScope: 'project:Aurora' });
    rerender(<TabBar {...props} />);
    expect(screen.getByText('Aurora Tab')).toBeTruthy();
    expect(screen.queryByText('General Tab')).toBeNull();
    expect(screen.queryByText('Homebase Tab')).toBeNull();
  });

  it('NotesListCard isolates scratches (ร่าง) per activeScope just like notes', () => {
    useNotesStore.setState({
      activeScope: 'all',
      scratches: [
        {
          id: 's-gen',
          title: 'General Scratch',
          path: 'scratch/General Scratch.md',
          scope: 'general',
          createdAt: 100,
          updatedAt: 200
        },
        {
          id: 's-aurora',
          title: 'Aurora Scratch',
          path: 'scratch/Aurora Scratch.md',
          scope: 'project:Aurora',
          createdAt: 100,
          updatedAt: 300
        },
        {
          id: 's-homebase',
          title: 'Homebase Scratch',
          path: 'scratch/Homebase Scratch.md',
          scope: 'project:Homebase',
          createdAt: 100,
          updatedAt: 400
        }
      ]
    });

    const props = {
      onOpenNote: vi.fn(),
      onOpenScratch: vi.fn(),
      onNewNote: vi.fn(),
      onNewScratch: vi.fn(),
      onQuickDeleteNote: vi.fn(),
      onQuickDeleteScratch: vi.fn(),
      onRenameNote: vi.fn(),
      onRequestClose: vi.fn(),
      onNotice: vi.fn()
    };

    const { rerender } = render(<NotesListCard {...props} />);
    fireEvent.click(screen.getByRole('tab', { name: /ร่าง \(1\)/ }));
    expect(screen.getByText('General Scratch')).toBeTruthy();
    expect(screen.queryByText('Aurora Scratch')).toBeNull();
    expect(screen.queryByText('Homebase Scratch')).toBeNull();

    useNotesStore.setState({ activeScope: 'project:Aurora' });
    rerender(<NotesListCard {...props} />);
    expect(screen.getByRole('tab', { name: /ร่าง \(1\)/ })).toBeTruthy();
    expect(screen.getByText('Aurora Scratch')).toBeTruthy();
    expect(screen.queryByText('General Scratch')).toBeNull();
    expect(screen.queryByText('Homebase Scratch')).toBeNull();
  });
});
