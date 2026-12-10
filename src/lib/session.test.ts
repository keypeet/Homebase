import { beforeEach, describe, expect, it } from 'vitest';
import { clearSession, loadSession, saveSession } from './session';
import type { SessionState } from './session';

function makeSession(overrides: Partial<SessionState> = {}): SessionState {
  return {
    tabs: [
      {
        id: 't1',
        title: 'hello',
        notePath: 'projects/Inbox/notes/hello.md',
        projectSlug: 'Inbox',
        content: '# hello',
        dirty: true,
        lineEnding: 'LF'
      }
    ],
    activeTabId: 't1',
    updatedAt: 1234,
    ...overrides
  };
}

describe('session (localStorage fallback in jsdom)', () => {
  beforeEach(async () => {
    localStorage.clear();
    await clearSession();
  });

  it('roundtrips a multi-tab session through saveSession/loadSession', async () => {
    const session = makeSession();
    await saveSession(session);
    expect(await loadSession()).toEqual(session);
  });

  it('returns null when stored session JSON is corrupted', async () => {
    localStorage.setItem('homebase:session:v2', '{not json');
    expect(await loadSession()).toBeNull();
  });

  it('migrates legacy plainmark:session:v2 key when homebase key is absent', async () => {
    const legacy = makeSession({ activeTabId: 'legacy-tab' });
    localStorage.setItem('plainmark:session:v2', JSON.stringify(legacy));
    expect(await loadSession()).toEqual(legacy);
    expect(localStorage.getItem('homebase:session:v2')).toBe(JSON.stringify(legacy));
  });

  it('does not copy corrupted plainmark:session:v2 into homebase:session:v2', async () => {
    localStorage.setItem('plainmark:session:v2', '{not json');
    expect(await loadSession()).toBeNull();
    expect(localStorage.getItem('homebase:session:v2')).toBeNull();
  });

  it('falls back to valid plainmark:session:v2 when homebase:session:v2 is corrupted', async () => {
    const legacy = makeSession({ activeTabId: 'rescued-tab' });
    localStorage.setItem('homebase:session:v2', '{broken json');
    localStorage.setItem('plainmark:session:v2', JSON.stringify(legacy));
    expect(await loadSession()).toEqual(legacy);
    expect(localStorage.getItem('homebase:session:v2')).toBe(JSON.stringify(legacy));
  });

  it('returns null when nothing is stored', async () => {
    expect(await loadSession()).toBeNull();
  });

  it('last write wins across successive saves', async () => {
    await saveSession(makeSession({ activeTabId: 'a' }));
    await saveSession(makeSession({ activeTabId: 'b' }));
    expect((await loadSession())?.activeTabId).toBe('b');
  });

  it('clearSession removes the stored session', async () => {
    await saveSession(makeSession());
    await clearSession();
    expect(await loadSession()).toBeNull();
  });
});
