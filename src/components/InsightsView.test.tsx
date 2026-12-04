import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { InsightsView } from './InsightsView';
import { useNotesStore } from '../store/notesStore';
import { useSettingsStore } from '../store/settingsStore';

const monthlyTimeline = {
  mode: 'monthly',
  availableYears: ['2026'],
  months: [
    {
      period: '2026-12',
      generatedAt: '2026-12-04T23:00:00',
      counts: { notes: 2, meetings: 1, knowledge: 3, digests: 1 },
      generalVsProject: {
        general: { notes: 1, meetings: 0, knowledge: 2 },
        projects: { PlainMark: { name: 'PlainMark', notes: 1, meetings: 1, knowledge: 1 } }
      },
      topics: [
        {
          topic: 'Rust',
          count: 2,
          generalCount: 2,
          projectCount: 0,
          projects: [],
          kind: 'general_emerging'
        },
        {
          topic: 'OpenVINO',
          count: 1,
          generalCount: 0,
          projectCount: 1,
          projects: ['PlainMark'],
          kind: 'project_active'
        }
      ],
      emergingGeneral: [
        {
          topic: 'Rust',
          count: 2,
          generalCount: 2,
          projectCount: 0,
          projects: [],
          kind: 'general_emerging'
        }
      ]
    }
  ]
};

const yearlyTimeline = {
  mode: 'yearly',
  year: '2026',
  availableYears: ['2026'],
  yearly: {
    year: '2026',
    generatedAt: '2026-12-04T23:00:00',
    months: Array.from({ length: 12 }, (_, idx) => ({
      month: `2026-${String(idx + 1).padStart(2, '0')}`,
      notes: idx === 11 ? 2 : 0,
      meetings: idx === 11 ? 1 : 0,
      knowledge: idx === 11 ? 3 : 0,
      digests: idx === 11 ? 1 : 0,
      topTopics: idx === 11 ? ['Rust', 'OpenVINO'] : []
    })),
    totals: { notes: 2, meetings: 1, knowledge: 3, digests: 1 },
    topTopics: monthlyTimeline.months[0].topics,
    emergingGeneral: monthlyTimeline.months[0].emergingGeneral
  }
};

const livingProfile = {
  profileDir: 'C:/Users/KeyPe/PlainMarkData/profile',
  activeProjectsContext: {
    content: '# Active Projects Context\n\n## PlainMark (`PlainMark`)',
    updatedAt: '2026-12-04T23:00:00'
  },
  learningAndGrowth: {
    content: '# Learning & Growth\n\n## แกน 1: สิ่งที่สนใจอ่าน',
    updatedAt: '2026-12-04T23:00:00'
  },
  availableMonths: ['2026-12'],
  availableYears: ['2026']
};

describe('InsightsView Personal Brain (Phase 4)', () => {
  beforeEach(() => {
    cleanup();
    vi.restoreAllMocks();
    useNotesStore.setState({
      activeScope: 'all',
      generalNotes: [],
      projects: []
    });
    useSettingsStore.setState({
      backendSettings: {
        appearance: { themeMode: 'system', accentColor: 'indigo', fontFamily: 'sarabun', fontSize: 15 },
        aiDefaults: {
          insights: { provider: 'lms', model: '', effort: 'medium' },
          meetings: { provider: 'lms', model: '', effort: 'medium' },
          knowledge: { provider: 'lms', model: '', effort: 'medium' },
          assistant: { provider: 'lms', model: '', effort: 'medium' }
        },
        sync: { autoSyncEnabled: false },
        backup: { enabled: true, destination: '', keepDaily: 7, keepWeekly: 4 },
        privacy: { defaultMeetingVisibility: 'local_only', redactPiiOnCloud: true }
      }
    });
  });

  it('renders monthly/yearly interests timeline, living profile tabs, and triggers refresh', async () => {
    let refreshCount = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/api/profile/interests') && url.includes('mode=yearly')) {
        return new Response(JSON.stringify(yearlyTimeline), { status: 200 });
      }
      if (url.includes('/api/profile/interests')) {
        return new Response(JSON.stringify(monthlyTimeline), { status: 200 });
      }
      if (url.includes('/api/profile/refresh') && init?.method === 'POST') {
        refreshCount += 1;
        return new Response(
          JSON.stringify({
            refreshedAt: '2026-12-04T23:05:00',
            monthsWritten: 1,
            yearsWritten: 1,
            profileDir: livingProfile.profileDir,
            latestMonth: '2026-12',
            latestYear: '2026',
            timeline: monthlyTimeline,
            profile: livingProfile
          }),
          { status: 200 }
        );
      }
      if (url.includes('/api/profile')) {
        return new Response(JSON.stringify(livingProfile), { status: 200 });
      }
      if (url.includes('/api/board')) {
        return new Response(JSON.stringify({ mode: 'columns', columns: [], cards: [], customColors: [] }), {
          status: 200
        });
      }
      if (url.includes('/api/meetings')) {
        return new Response(JSON.stringify({ items: [], total: 0, inboxItems: [], brokenItems: [] }), {
          status: 200
        });
      }
      if (url.includes('/api/knowledge')) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }
      return new Response('{}', { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);

    const onNotice = vi.fn();
    render(
      <InsightsView
        boardRefreshKey={0}
        onSelectSection={vi.fn()}
        onOpenNote={vi.fn()}
        onRequestClose={vi.fn()}
        onNotice={onNotice}
      />
    );

    await screen.findByText(/Rust · 2 \(ทั่วไป\)/);
    expect(screen.getByText(/OpenVINO · 1 \(โปรเจค\)/)).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'รายปี' }));
    await screen.findByText(/รวมทั้งปี 2026/);
    expect(screen.getByText('ธ.ค.')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'ภาพรวมโปรเจค' }));
    await screen.findByText(/# Active Projects Context/);

    fireEvent.click(screen.getByRole('button', { name: 'การเรียนรู้และเติบโต' }));
    await screen.findByText(/# Learning & Growth/);

    fireEvent.click(screen.getByRole('button', { name: /รีเฟรชโปรไฟล์/i }));
    await waitFor(() => {
      expect(refreshCount).toBe(1);
    });
    expect(onNotice).toHaveBeenCalledWith('อัปเดตไทม์ไลน์ความสนใจและ Living Profile แล้ว');
  });
});
