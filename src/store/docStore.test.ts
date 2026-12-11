import { beforeEach, describe, expect, it } from 'vitest';
import { resolveTabScope, useDocStore } from './docStore';

describe('docStore.hydrate', () => {
  beforeEach(() => {
    useDocStore.getState().newDocument();
  });

  it('restores a dirty session and keeps dirty=true after identical setContent', () => {
    useDocStore.getState().hydrate({
      content: 'unsaved work',
      filePath: null,
      fileName: 'untitled.md',
      notePath: null,
      dirty: true
    });
    expect(useDocStore.getState().dirty).toBe(true);

    // การพิมพ์ที่ได้ content เท่าเดิมต้องไม่ล้างสถานะ dirty
    useDocStore.getState().setContent('unsaved work');
    expect(useDocStore.getState().dirty).toBe(true);
  });

  it('restores a clean session as not dirty', () => {
    useDocStore.getState().hydrate({
      content: 'saved doc',
      filePath: 'C:\\docs\\a.md',
      fileName: 'a.md',
      notePath: null,
      dirty: false
    });
    const state = useDocStore.getState();
    expect(state.dirty).toBe(false);
    expect(state.lastSavedContent).toBe('saved doc');
    expect(state.file).toEqual({ path: 'C:\\docs\\a.md', name: 'a.md' });
  });

  it('restores notePath', () => {
    useDocStore.getState().hydrate({
      content: 'note body',
      filePath: 'C:\\Documents\\Homebase\\2026-07-02\\โน้ตใหม่.md',
      fileName: 'โน้ตใหม่.md',
      notePath: 'C:\\Documents\\Homebase\\2026-07-02\\โน้ตใหม่.md',
      dirty: false
    });
    expect(useDocStore.getState().notePath).toBe('C:\\Documents\\Homebase\\2026-07-02\\โน้ตใหม่.md');
  });

  it('newDocument clears notePath', () => {
    useDocStore.getState().setNotePath('C:\\Documents\\Homebase\\x\\y.md');
    useDocStore.getState().newDocument();
    expect(useDocStore.getState().notePath).toBeNull();
  });

  it('supports multi-tab open, switch, rename sync, and close within same scope', () => {
    const store = useDocStore.getState();
    store.openNoteTab({ path: 'projects/Inbox/notes/a.md', name: 'a', projectSlug: 'Inbox' }, 'AAA');
    store.openNoteTab({ path: 'projects/Inbox/notes/b.md', name: 'b', projectSlug: 'Inbox' }, 'BBB');
    const inboxTabs = () =>
      useDocStore.getState().tabs.filter((t) => resolveTabScope(t) === 'project:Inbox');
    expect(inboxTabs()).toHaveLength(2);
    expect(useDocStore.getState().content).toBe('BBB');

    // Reopening already-open note activates existing tab without duplicating
    useDocStore.getState().openNoteTab({ path: 'projects/Inbox/notes/a.md', name: 'a', projectSlug: 'Inbox' }, 'AAA');
    expect(inboxTabs()).toHaveLength(2);
    expect(useDocStore.getState().content).toBe('AAA');

    // Sync rename updates tab path & title
    useDocStore.getState().syncNoteMeta('projects/Inbox/notes/a.md', {
      path: 'projects/Inbox/notes/a2.md',
      name: 'a2',
      projectSlug: 'Inbox'
    });
    expect(useDocStore.getState().notePath).toBe('projects/Inbox/notes/a2.md');

    // Close active tab falls back cleanly to remaining tab in same scope
    useDocStore.getState().closeTab(useDocStore.getState().activeTabId);
    expect(inboxTabs()).toHaveLength(1);
    expect(useDocStore.getState().content).toBe('BBB');
  });

  it('isolates tabs per scope and preserves active tab across scope switches', () => {
    const store = useDocStore.getState();
    store.openNoteTab({ path: 'projects/Alpha/notes/a1.md', name: 'a1', projectSlug: 'Alpha' }, 'A1');
    store.openNoteTab({ path: 'projects/Alpha/notes/a2.md', name: 'a2', projectSlug: 'Alpha' }, 'A2');
    store.openNoteTab({ path: 'projects/Beta/notes/b1.md', name: 'b1', projectSlug: 'Beta' }, 'B1');

    // Switching back to Alpha restores a2 (remembered active tab)
    expect(useDocStore.getState().activateScope('project:Alpha')).toBe(true);
    expect(useDocStore.getState().notePath).toBe('projects/Alpha/notes/a2.md');

    // Switching to a scope with no tabs creates an empty scoped tab and returns false
    expect(useDocStore.getState().activateScope('project:Gamma')).toBe(false);
    expect(useDocStore.getState().notePath).toBeNull();
    expect(useDocStore.getState().content).toBe('');

    // Switching back to Beta restores b1
    expect(useDocStore.getState().activateScope('project:Beta')).toBe(true);
    expect(useDocStore.getState().notePath).toBe('projects/Beta/notes/b1.md');
  });

  it('keeps other scopes untouched when closing tabs in one scope', () => {
    const store = useDocStore.getState();
    store.openNoteTab({ path: 'projects/Alpha/notes/a1.md', name: 'a1', projectSlug: 'Alpha' }, 'A1');
    store.openNoteTab({ path: 'projects/Alpha/notes/a2.md', name: 'a2', projectSlug: 'Alpha' }, 'A2');
    store.openNoteTab({ path: 'projects/Beta/notes/b1.md', name: 'b1', projectSlug: 'Beta' }, 'B1');

    const a1Id = useDocStore.getState().tabs.find((t) => t.notePath === 'projects/Alpha/notes/a1.md')!.id;
    useDocStore.getState().closeOtherTabs(a1Id);

    const remainingPaths = useDocStore
      .getState()
      .tabs.filter((t) => t.notePath !== null)
      .map((t) => t.notePath);
    expect(remainingPaths).toEqual(['projects/Alpha/notes/a1.md', 'projects/Beta/notes/b1.md']);

    // Closing the only tab in Alpha creates an empty Alpha tab without touching Beta
    useDocStore.getState().closeTab(a1Id);
    const tabsAfter = useDocStore.getState().tabs;
    expect(tabsAfter.some((t) => t.notePath === 'projects/Beta/notes/b1.md')).toBe(true);
    expect(useDocStore.getState().notePath).toBeNull();
  });

  it('migrates tab scope and activeTabByScope on syncProjectSlug', () => {
    const store = useDocStore.getState();
    store.openNoteTab({ path: 'projects/OldName/notes/n1.md', name: 'n1', projectSlug: 'OldName' }, 'hello');
    useDocStore.getState().syncProjectSlug('OldName', 'NewName');

    const state = useDocStore.getState();
    expect(state.projectSlug).toBe('NewName');
    expect(state.notePath).toBe('projects/NewName/notes/n1.md');
    expect(state.activeTabByScope['project:NewName']).toBe(state.activeTabId);
    expect(state.activeTabByScope['project:OldName']).toBeUndefined();
  });
});
