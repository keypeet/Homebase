import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { KnowledgeView } from './KnowledgeView';
import { useNotesStore } from '../store/notesStore';

const baseItem = {
  id: 'know-1',
  scope: 'general',
  title: 'คู่มือ OpenVINO',
  url: 'https://example.com/openvino',
  sourceType: 'web',
  reason: 'ไอเดียต่อยอด',
  summary: '',
  read: false,
  date: '2026-12-03',
  createdAt: 1000,
  updatedAt: 1000
};

describe('KnowledgeView (Phase 3)', () => {
  beforeEach(() => {
    cleanup();
    vi.restoreAllMocks();
    useNotesStore.setState({
      activeScope: 'all',
      projects: [
        {
          slug: 'PlainMark',
          name: 'PlainMark',
          path: 'projects/PlainMark',
          createdAt: 100,
          repoPath: null,
          glossary: [],
          hidden: false,
          notes: []
        }
      ]
    });
  });

  it('captures a URL via /api/knowledge/capture and summarizes + generates digest + pins to board', async () => {
    let itemsState = [baseItem];
    let digestsState: unknown[] = [];
    let savedBoardBody: Record<string, unknown> | null = null;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes('/api/knowledge/digests/2026-12-03/generate') && init?.method === 'POST') {
        const digest = {
          date: '2026-12-03',
          interestHeadline: 'สนใจ AI ในเครื่องบน Intel Arc',
          digestMarkdown: '# Daily Digest',
          digestBody: 'เชื่อมโยง OpenVINO เข้ากับงานจริง',
          interestSignals: ['OpenVINO'],
          itemCount: 1,
          itemIds: ['know-1']
        };
        digestsState = [digest];
        return new Response(JSON.stringify(digest), { status: 200 });
      }
      if (url.includes('/api/knowledge/digests')) {
        return new Response(JSON.stringify({ digests: digestsState }), { status: 200 });
      }
      if (url.includes('/api/knowledge/capture') && init?.method === 'POST') {
        const body = JSON.parse(String(init.body || '{}'));
        const created = {
          ...baseItem,
          id: 'know-2',
          url: body.url,
          title: body.title || 'บทความใหม่',
          date: '2026-12-03'
        };
        itemsState = [created, ...itemsState];
        return new Response(JSON.stringify(created), { status: 200 });
      }
      if (url.includes('/api/knowledge/know-1/summarize') && init?.method === 'POST') {
        const updated = {
          ...baseItem,
          summary: 'สรุปย่อ',
          whatIsIt: 'รัน AI บน GPU ในเครื่อง',
          keyPoints: ['ไม่ต้องส่งข้อมูลออกนอกเครื่อง'],
          howToApply: 'ใช้กับระบบถอดเสียงและอ่านสไลด์',
          tags: ['openvino', 'local-ai'],
          suggestedProject: 'PlainMark',
          provenance: {
            provider: 'lms',
            model: 'qwen3-local',
            effort: 'medium',
            prompt_version: 'knowledge-item-v1',
            generated_at: '2026-12-03T10:00:00',
            source_hash: 'abc'
          }
        };
        itemsState = itemsState.map((x) => (x.id === 'know-1' ? updated : x));
        return new Response(JSON.stringify(updated), { status: 200 });
      }
      if (url.includes('/api/board') && (!init || init.method !== 'PUT')) {
        return new Response(
          JSON.stringify({
            mode: 'columns',
            columns: [{ id: 'todo', title: 'ต้องทำต่อ' }],
            cards: [],
            customColors: []
          }),
          { status: 200 }
        );
      }
      if (url.includes('/api/board') && init?.method === 'PUT') {
        savedBoardBody = JSON.parse(String(init.body || '{}'));
        return new Response(JSON.stringify(savedBoardBody), { status: 200 });
      }
      if (url.includes('/api/knowledge')) {
        return new Response(JSON.stringify({ items: itemsState }), { status: 200 });
      }
      return new Response('{}', { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<KnowledgeView onNotice={vi.fn()} />);
    await screen.findByText('คู่มือ OpenVINO');

    // Quick Capture URL
    const urlInput = screen.getByPlaceholderText(/วางลิงก์/i);
    fireEvent.change(urlInput, { target: { value: 'https://example.com/new-doc' } });
    fireEvent.click(screen.getByRole('button', { name: /เก็บความรู้/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        '/api/knowledge/capture',
        expect.objectContaining({ method: 'POST' })
      );
    });

    // Summarize item -> renders 3-box explainer, tags, provenance, and suggested project chip
    const summarizeBtns = screen.getAllByRole('button', { name: /ย่อยด้วย AI/i });
    fireEvent.click(summarizeBtns[summarizeBtns.length - 1]);

    await screen.findByText('รัน AI บน GPU ในเครื่อง');
    expect(screen.getByText('ไม่ต้องส่งข้อมูลออกนอกเครื่อง')).toBeTruthy();
    expect(screen.getByText('ใช้กับระบบถอดเสียงและอ่านสไลด์')).toBeTruthy();
    expect(screen.getByText('#openvino')).toBeTruthy();
    expect(screen.getByText(/สรุปโดย lms · qwen3-local/i)).toBeTruthy();
    expect(screen.getByRole('button', { name: /แนะนำย้ายเข้า: PlainMark/i })).toBeTruthy();

    // Generate daily digest
    fireEvent.click(screen.getByRole('button', { name: /สรุปรายวัน/i }));
    await screen.findByText('สนใจ AI ในเครื่องบน Intel Arc');

    // Pin to board
    const pinBtns = screen.getAllByRole('button', { name: /แปะขึ้นกระดาน/i });
    fireEvent.click(pinBtns[0]);
    await waitFor(() => {
      expect(savedBoardBody).not.toBeNull();
    });
  });

  it('shows clear warning banner with reason when extraction is failed, partial, or empty', async () => {
    const warnItems = [
      {
        ...baseItem,
        id: 'warn-web',
        title: 'JS Page',
        fetchStatus: 'failed',
        fetchError: 'เว็บปฏิเสธการเข้าถึง (HTTP 403 — อาจติดล็อกอินหรือ paywall)'
      },
      {
        ...baseItem,
        id: 'warn-yt',
        sourceType: 'youtube',
        title: 'Clip No Subs',
        fetchStatus: 'partial',
        fetchError: 'ไม่พบซับไตเติล/คำบรรยายอัตโนมัติในคลิปนี้ (เก็บได้เฉพาะชื่อคลิป)'
      },
      {
        ...baseItem,
        id: 'warn-img',
        sourceType: 'image',
        url: '',
        title: 'chart.png',
        fetchStatus: 'empty',
        fetchError: 'ไม่พบตัวหนังสือในภาพนี้ (เช่น ภาพกราฟหรือรูปถ่าย)'
      }
    ];

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/api/knowledge/digests')) {
          return new Response(JSON.stringify({ digests: [] }), { status: 200 });
        }
        return new Response(JSON.stringify({ items: warnItems }), { status: 200 });
      })
    );

    render(<KnowledgeView onNotice={vi.fn()} />);
    await screen.findByText(/เว็บปฏิเสธการเข้าถึง/);
    expect(screen.getByText(/ไม่พบซับไตเติล\/คำบรรยายอัตโนมัติในคลิปนี้/)).toBeTruthy();
    expect(screen.getByText(/ไม่พบตัวหนังสือในภาพนี้/)).toBeTruthy();
  });

  it('toggles capture card open and collapsed', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/api/knowledge/digests')) {
          return new Response(JSON.stringify({ digests: [] }), { status: 200 });
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      })
    );

    render(<KnowledgeView onNotice={vi.fn()} />);
    await screen.findByPlaceholderText(/วางลิงก์/i);

    fireEvent.click(screen.getByRole('button', { name: /พับเก็บ/i }));
    expect(screen.queryByPlaceholderText(/วางลิงก์/i)).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /เปิดฟอร์มเก็บความรู้/i }));
    expect(screen.getByPlaceholderText(/วางลิงก์/i)).toBeTruthy();
  });
});
