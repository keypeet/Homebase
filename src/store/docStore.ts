import { create } from 'zustand';
import type { CursorPosition, FileRecord, LineEnding, TabDocument } from '../types';

export interface HydrateSession {
  content: string;
  filePath: string | null;
  fileName: string;
  notePath: string | null;
  dirty: boolean;
}

export interface HydrateTabsPayload {
  tabs: Array<{
    id: string;
    title: string;
    notePath: string | null;
    projectSlug: string | null;
    scope?: string | null;
    content: string;
    dirty: boolean;
    lineEnding?: LineEnding;
  }>;
  activeTabId: string | null;
}

export function normalizeNoteScope(scope: string | null | undefined): string {
  if (!scope || scope === 'all' || scope === 'general' || scope === '_general') {
    return 'general';
  }
  return scope.startsWith('project:') ? scope : `project:${scope}`;
}

export function resolveTabScope(tab: {
  scope?: string | null;
  notePath?: string | null;
  projectSlug?: string | null;
}): string {
  if (tab.scope) {
    return normalizeNoteScope(tab.scope);
  }
  const normalizedPath = tab.notePath?.replace(/\\/g, '/');
  if (normalizedPath) {
    if (normalizedPath.startsWith('general/')) {
      return 'general';
    }
    const projectMatch = /^projects\/([^/]+)\//.exec(normalizedPath);
    if (projectMatch) {
      return `project:${projectMatch[1]}`;
    }
  }
  if (tab.projectSlug) {
    return tab.projectSlug === 'general' || tab.projectSlug === '_general'
      ? 'general'
      : `project:${tab.projectSlug}`;
  }
  return 'general';
}

const dirtySentinel = '\u0000';

let tabSeq = 1;
function nextTabId(): string {
  return `tab-${Date.now()}-${tabSeq++}`;
}

function detectLineEnding(text: string): LineEnding {
  return text.includes('\r\n') ? 'CRLF' : 'LF';
}

function normalizeNewlines(text: string): string {
  return text.replace(/\r\n/g, '\n');
}

function makeScratchTab(title = 'Untitled', content = '', scope = 'general'): TabDocument {
  const normalized = normalizeNewlines(content);
  return {
    id: nextTabId(),
    title,
    notePath: null,
    projectSlug: null,
    scope: normalizeNoteScope(scope),
    content: normalized,
    lastSavedContent: normalized,
    dirty: false,
    lineEnding: detectLineEnding(content),
    cursor: { line: 1, column: 1 }
  };
}

function activeFields(
  tabs: TabDocument[],
  activeTabId: string,
  prevMap: Record<string, string> = {}
) {
  const active = tabs.find((t) => t.id === activeTabId) ?? tabs[0];
  const nextMap = { ...prevMap, [resolveTabScope(active)]: active.id };
  return {
    tabs,
    activeTabId: active.id,
    activeTabByScope: nextMap,
    content: active.content,
    file: { path: active.notePath, name: active.title.endsWith('.md') ? active.title : `${active.title}.md` } as FileRecord,
    notePath: active.notePath,
    projectSlug: active.projectSlug,
    scratchId: active.scratchId ?? null,
    dirty: active.dirty,
    cursor: active.cursor,
    lineEnding: active.lineEnding,
    lastSavedContent: active.lastSavedContent
  };
}

interface DocState {
  tabs: TabDocument[];
  activeTabId: string;
  activeTabByScope: Record<string, string>;
  // Mirrored active-tab fields for fast selector access
  content: string;
  file: FileRecord;
  notePath: string | null;
  projectSlug: string | null;
  scratchId: string | null;
  dirty: boolean;
  cursor: CursorPosition;
  lineEnding: LineEnding;
  lastSavedContent: string;

  setContent: (content: string, markDirty?: boolean) => void;
  setCursor: (cursor: CursorPosition) => void;
  setLineEnding: (lineEnding: LineEnding) => void;
  setFile: (file: FileRecord) => void;
  setNotePath: (notePath: string | null) => void;
  markSaved: (content?: string) => void;
  markTabSaved: (tabId: string, content?: string) => void;
  newDocument: () => void;

  openNoteTab: (note: { path: string; name: string; projectSlug: string }, content: string) => void;
  openScratchTab: (title?: string, content?: string, scope?: string) => void;
  openPersistedScratchTab: (scratch: { id: string; title: string; content: string }, scope?: string) => void;
  activateScope: (scope: string) => boolean;
  setActiveTab: (tabId: string) => void;
  closeTab: (tabId: string) => void;
  closeOtherTabs: (tabId: string) => void;
  closeTabsToRight: (tabId: string) => void;
  syncNoteMeta: (oldPath: string, next: { path: string; name: string; projectSlug: string }) => void;
  syncProjectSlug: (oldSlug: string, newSlug: string) => void;
  closeNotePath: (notePath: string) => void;
  hydrate: (session: HydrateSession) => void;
  hydrateTabs: (payload: HydrateTabsPayload) => void;
}

const initialTab = makeScratchTab('Untitled', '');

export const useDocStore = create<DocState>((set, get) => ({
  ...activeFields([initialTab], initialTab.id),

  setContent: (content, markDirty = true) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const nextTabs = tabs.map((tab) => {
      if (tab.id !== activeTabId) return tab;
      const dirty = markDirty ? content !== tab.lastSavedContent : tab.dirty;
      return { ...tab, content, dirty };
    });
    set(activeFields(nextTabs, activeTabId, activeTabByScope));
  },

  setCursor: (cursor) => {
    const { tabs, activeTabId } = get();
    const nextTabs = tabs.map((tab) => (tab.id === activeTabId ? { ...tab, cursor } : tab));
    set({ tabs: nextTabs, cursor });
  },

  setLineEnding: (lineEnding) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const nextTabs = tabs.map((tab) => (tab.id === activeTabId ? { ...tab, lineEnding, dirty: true } : tab));
    set(activeFields(nextTabs, activeTabId, activeTabByScope));
  },

  setFile: (file) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const title = file.name.replace(/\.md$/i, '') || 'Untitled';
    const nextTabs = tabs.map((tab) => (tab.id === activeTabId ? { ...tab, title, notePath: tab.notePath } : tab));
    set({ ...activeFields(nextTabs, activeTabId, activeTabByScope), file });
  },

  setNotePath: (notePath) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const nextTabs = tabs.map((tab) => (tab.id === activeTabId ? { ...tab, notePath } : tab));
    set(activeFields(nextTabs, activeTabId, activeTabByScope));
  },

  markSaved: (content) => {
    get().markTabSaved(get().activeTabId, content);
  },

  markTabSaved: (tabId, content) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const nextTabs = tabs.map((tab) => {
      if (tab.id !== tabId) return tab;
      const saved = content ?? tab.content;
      return { ...tab, dirty: false, lastSavedContent: saved };
    });
    set(activeFields(nextTabs, activeTabId, activeTabByScope));
  },

  newDocument: () => {
    const fresh = makeScratchTab('Untitled', '');
    set(activeFields([fresh], fresh.id, {}));
  },

  openNoteTab: (note, rawContent) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const content = normalizeNewlines(rawContent);
    const lineEnding = detectLineEnding(rawContent);
    const noteScope = resolveTabScope({ notePath: note.path, projectSlug: note.projectSlug });
    const existing = tabs.find((tab) => tab.notePath === note.path);
    if (existing) {
      const nextTabs = tabs.map((tab) =>
        tab.id === existing.id
          ? !tab.dirty
            ? {
                ...tab,
                title: note.name,
                projectSlug: note.projectSlug,
                scope: noteScope,
                content,
                lastSavedContent: content,
                lineEnding
              }
            : { ...tab, scope: noteScope }
          : tab
      );
      set(activeFields(nextTabs, existing.id, activeTabByScope));
      return;
    }

    const active = tabs.find((t) => t.id === activeTabId);
    const canReuseActive =
      active &&
      !active.notePath &&
      !active.scratchId &&
      !active.dirty &&
      active.content.length === 0 &&
      resolveTabScope(active) === noteScope;
    const nextTab: TabDocument = {
      id: canReuseActive ? active.id : nextTabId(),
      title: note.name,
      notePath: note.path,
      projectSlug: note.projectSlug,
      scope: noteScope,
      content,
      lastSavedContent: content,
      dirty: false,
      lineEnding,
      cursor: { line: 1, column: 1 }
    };
    const nextTabs = canReuseActive
      ? tabs.map((tab) => (tab.id === active.id ? nextTab : tab))
      : [...tabs, nextTab];
    set(activeFields(nextTabs, nextTab.id, activeTabByScope));
  },

  openScratchTab: (title = 'Untitled', content = '', scope) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const active = tabs.find((t) => t.id === activeTabId);
    const targetScope = scope ? normalizeNoteScope(scope) : resolveTabScope(active ?? {});
    const fresh = makeScratchTab(title.replace(/\.md$/i, '') || 'Untitled', content, targetScope);
    set(activeFields([...tabs, fresh], fresh.id, activeTabByScope));
  },

  openPersistedScratchTab: (scratch, scope) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const active = tabs.find((t) => t.id === activeTabId);
    const targetScope = scope ? normalizeNoteScope(scope) : resolveTabScope(active ?? {});
    const existing = tabs.find((tab) => tab.scratchId === scratch.id);
    if (existing) {
      const nextTabs = tabs.map((tab) =>
        tab.id === existing.id ? { ...tab, scope: targetScope } : tab
      );
      set(activeFields(nextTabs, existing.id, activeTabByScope));
      return;
    }
    const normalized = normalizeNewlines(scratch.content);
    const canReuse =
      active &&
      !active.notePath &&
      !active.scratchId &&
      !active.dirty &&
      active.content.length === 0 &&
      resolveTabScope(active) === targetScope;
    const nextTab: TabDocument = {
      id: canReuse ? active.id : nextTabId(),
      title: scratch.title,
      notePath: null,
      projectSlug: null,
      scratchId: scratch.id,
      scope: targetScope,
      content: normalized,
      lastSavedContent: normalized,
      dirty: false,
      lineEnding: detectLineEnding(scratch.content),
      cursor: { line: 1, column: 1 }
    };
    const nextTabs = canReuse
      ? tabs.map((t) => (t.id === active.id ? nextTab : t))
      : [...tabs, nextTab];
    set(activeFields(nextTabs, nextTab.id, activeTabByScope));
  },

  activateScope: (scope) => {
    const { tabs, activeTabByScope } = get();
    const targetScope = normalizeNoteScope(scope);
    const scopeTabs = tabs.filter((t) => resolveTabScope(t) === targetScope);
    if (scopeTabs.length > 0) {
      const rememberedId = activeTabByScope[targetScope];
      const picked = scopeTabs.find((t) => t.id === rememberedId) ?? scopeTabs[0];
      set(activeFields(tabs, picked.id, activeTabByScope));
      return true;
    }
    const fresh = makeScratchTab('Untitled', '', targetScope);
    set(activeFields([...tabs, fresh], fresh.id, activeTabByScope));
    return false;
  },

  setActiveTab: (tabId) => {
    const { tabs, activeTabByScope } = get();
    if (!tabs.some((tab) => tab.id === tabId)) return;
    set(activeFields(tabs, tabId, activeTabByScope));
  },

  closeTab: (tabId) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const target = tabs.find((tab) => tab.id === tabId);
    if (!target) return;
    const targetScope = resolveTabScope(target);
    const sameScope = tabs.filter((t) => resolveTabScope(t) === targetScope);
    const scopeIdx = sameScope.findIndex((t) => t.id === tabId);
    const remaining = tabs.filter((tab) => tab.id !== tabId);
    const remainingSameScope = remaining.filter((t) => resolveTabScope(t) === targetScope);

    if (activeTabId === tabId) {
      if (remainingSameScope.length === 0) {
        const fresh = makeScratchTab('Untitled', '', targetScope);
        set(activeFields([...remaining, fresh], fresh.id, activeTabByScope));
        return;
      }
      const nextActive = remainingSameScope[Math.min(scopeIdx, remainingSameScope.length - 1)];
      set(activeFields(remaining, nextActive.id, activeTabByScope));
      return;
    }

    if (remaining.length === 0) {
      const fresh = makeScratchTab('Untitled', '', 'general');
      set(activeFields([fresh], fresh.id, activeTabByScope));
      return;
    }

    const nextMap = { ...activeTabByScope };
    if (nextMap[targetScope] === tabId) {
      if (remainingSameScope.length > 0) {
        nextMap[targetScope] = remainingSameScope[Math.min(scopeIdx, remainingSameScope.length - 1)].id;
      } else {
        delete nextMap[targetScope];
      }
    }
    set(activeFields(remaining, activeTabId, nextMap));
  },

  closeOtherTabs: (tabId) => {
    const { tabs, activeTabByScope } = get();
    const target = tabs.find((t) => t.id === tabId);
    if (!target) return;
    const targetScope = resolveTabScope(target);
    const kept = tabs.filter((t) => resolveTabScope(t) !== targetScope || t.id === tabId);
    set(activeFields(kept, target.id, activeTabByScope));
  },

  closeTabsToRight: (tabId) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const target = tabs.find((t) => t.id === tabId);
    if (!target) return;
    const targetScope = resolveTabScope(target);
    const targetIdx = tabs.findIndex((t) => t.id === tabId);
    const kept = tabs.filter((t, idx) => resolveTabScope(t) !== targetScope || idx <= targetIdx);
    const nextActive = kept.some((t) => t.id === activeTabId) ? activeTabId : target.id;
    set(activeFields(kept, nextActive, activeTabByScope));
  },

  syncNoteMeta: (oldPath, next) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    let changed = false;
    const nextScope = resolveTabScope({ notePath: next.path, projectSlug: next.projectSlug });
    const nextTabs = tabs.map((tab) => {
      if (tab.notePath !== oldPath) return tab;
      changed = true;
      return { ...tab, notePath: next.path, title: next.name, projectSlug: next.projectSlug, scope: nextScope };
    });
    if (changed) set(activeFields(nextTabs, activeTabId, activeTabByScope));
  },

  syncProjectSlug: (oldSlug, newSlug) => {
    if (!oldSlug || oldSlug === newSlug) return;
    const { tabs, activeTabId, activeTabByScope } = get();
    const oldPrefix = `projects/${oldSlug}/`;
    const newPrefix = `projects/${newSlug}/`;
    const oldScope = `project:${oldSlug}`;
    const newScope = `project:${newSlug}`;
    let changed = false;
    const nextTabs = tabs.map((tab) => {
      if (tab.projectSlug !== oldSlug && tab.scope !== oldScope) return tab;
      changed = true;
      const nextNotePath =
        tab.notePath && tab.notePath.replace(/\\/g, '/').startsWith(oldPrefix)
          ? `${newPrefix}${tab.notePath.replace(/\\/g, '/').slice(oldPrefix.length)}`
          : tab.notePath;
      return { ...tab, projectSlug: newSlug, scope: newScope, notePath: nextNotePath };
    });
    const nextMap = { ...activeTabByScope };
    if (nextMap[oldScope]) {
      nextMap[newScope] = nextMap[oldScope];
      delete nextMap[oldScope];
      changed = true;
    }
    if (changed) set(activeFields(nextTabs, activeTabId, nextMap));
  },

  closeNotePath: (notePath) => {
    const { tabs, activeTabId, activeTabByScope } = get();
    const removedActive = tabs.find((t) => t.id === activeTabId && t.notePath === notePath);
    const remaining = tabs.filter((tab) => tab.notePath !== notePath);
    if (remaining.length === tabs.length) return;
    if (remaining.length === 0) {
      const targetScope = removedActive ? resolveTabScope(removedActive) : 'general';
      const fresh = makeScratchTab('Untitled', '', targetScope);
      set(activeFields([fresh], fresh.id, {}));
      return;
    }
    if (removedActive) {
      const targetScope = resolveTabScope(removedActive);
      const sameScope = remaining.filter((t) => resolveTabScope(t) === targetScope);
      if (sameScope.length > 0) {
        set(activeFields(remaining, sameScope[0].id, activeTabByScope));
      } else {
        const fresh = makeScratchTab('Untitled', '', targetScope);
        set(activeFields([...remaining, fresh], fresh.id, activeTabByScope));
      }
      return;
    }
    set(activeFields(remaining, activeTabId, activeTabByScope));
  },

  hydrate: (session) => {
    const title = session.fileName.replace(/\.md$/i, '') || 'Untitled';
    const tab: TabDocument = {
      id: nextTabId(),
      title,
      notePath: session.notePath,
      projectSlug: null,
      scope: resolveTabScope({ notePath: session.notePath }),
      content: session.content,
      lastSavedContent: session.dirty ? session.content + dirtySentinel : session.content,
      dirty: session.dirty,
      lineEnding: detectLineEnding(session.content),
      cursor: { line: 1, column: 1 }
    };
    set({
      ...activeFields([tab], tab.id, {}),
      file: { path: session.filePath, name: session.fileName }
    });
  },

  hydrateTabs: (payload) => {
    if (!payload.tabs.length) return;
    const hydrated: TabDocument[] = payload.tabs.map((item) => ({
      id: item.id || nextTabId(),
      title: item.title || 'Untitled',
      notePath: item.notePath,
      projectSlug: item.projectSlug,
      scope: resolveTabScope(item),
      content: item.content,
      lastSavedContent: item.dirty ? item.content + dirtySentinel : item.content,
      dirty: item.dirty,
      lineEnding: item.lineEnding ?? detectLineEnding(item.content),
      cursor: { line: 1, column: 1 }
    }));
    const activeId =
      payload.activeTabId && hydrated.some((t) => t.id === payload.activeTabId)
        ? payload.activeTabId
        : hydrated[0].id;
    const initialMap: Record<string, string> = {};
    for (const tab of hydrated) {
      const sc = resolveTabScope(tab);
      if (!initialMap[sc]) initialMap[sc] = tab.id;
    }
    set(activeFields(hydrated, activeId, initialMap));
  }
}));
