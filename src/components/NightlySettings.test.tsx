import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '../lib/api';
import { SettingsView } from './SettingsView';
import { useNotesStore } from '../store/notesStore';
import { useSettingsStore } from '../store/settingsStore';

describe('SettingsView sync schedule and recovery UI', () => {
  beforeEach(() => {
    cleanup();
    vi.restoreAllMocks();
    useNotesStore.setState({
      dataRoot: 'C:\\Users\\KeyPe\\HomebaseData',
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
        sync: {
          autoSyncEnabled: true,
          schedule: {
            enabled: false,
            time: '05:00',
            runAtLogon: true,
            steps: {
              scanRepos: true,
              aiInsights: true,
              refreshProfile: true,
              backup: false
            }
          }
        },
        backup: { enabled: true, destination: '', keepDaily: 7, keepWeekly: 4 },
        privacy: { defaultMeetingVisibility: 'local_only', redactPiiOnCloud: true }
      },
      patchBackendSettings: vi.fn().mockResolvedValue(undefined)
    });
  });

  it('allows changing daily run time, registering Task Scheduler, and retrying failed AI scopes', async () => {
    vi.spyOn(api, 'apiGetNightlyStatus').mockResolvedValue({
      health: {
        status: 'warning',
        date: '2026-12-13',
        startedAt: '2026-12-13T05:00:00',
        finishedAt: '2026-12-13T05:00:05',
        trigger: 'scheduled',
        ranSteps: ['scanRepos', 'aiInsights'],
        failedSteps: ['aiInsights'],
        pendingAiScopes: [{ scope: 'project:MentorOS', error: 'LM Studio offline' }],
        stepResults: {},
        message: 'ยังไม่ได้รัน AI สรุป (1 ขอบเขต)'
      },
      task: {
        supported: true,
        registered: false,
        state: 'missing'
      },
      logTail: '05:00:00 aiInsights warning'
    });
    const regSpy = vi.spyOn(api, 'apiRegisterNightlyTask').mockResolvedValue({
      task: {
        supported: true,
        registered: true,
        scheduledTime: '06:15',
        state: 'Ready'
      }
    });
    const runSpy = vi.spyOn(api, 'apiRunNightly').mockResolvedValue({
      health: {
        status: 'ok',
        date: '2026-12-13',
        startedAt: '2026-12-13T08:00:00',
        finishedAt: '2026-12-13T08:00:10',
        trigger: 'manual',
        ranSteps: ['aiInsights'],
        failedSteps: [],
        pendingAiScopes: [],
        stepResults: {},
        message: 'รันอัปเดตประจำวันเรียบร้อยแล้ว'
      },
      logTail: '08:00:10 nightly end status=ok'
    });

    const onNotice = vi.fn();
    render(<SettingsView onNotice={onNotice} />);

    fireEvent.click(screen.getByRole('tab', { name: 'อัปเดตอัตโนมัติ' }));

    await waitFor(() => {
      expect(screen.getByText(/พบขั้นที่ยังไม่ได้รัน \/ รอซ่อมย้อนหลัง/)).toBeTruthy();
    });
    expect(screen.getByText(/LM Studio offline/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText('เวลาที่รันอัตโนมัติ'), {
      target: { value: '06:15' }
    });
    fireEvent.click(screen.getByRole('button', { name: /บันทึก & เปิดตารางเวลา/i }));

    await waitFor(() => {
      expect(regSpy).toHaveBeenCalledWith({ time: '06:15', runAtLogon: true });
    });

    fireEvent.click(screen.getByRole('button', { name: /ซ่อม \/ รันย้อนหลัง/i }));
    await waitFor(() => {
      expect(runSpy).toHaveBeenCalledWith({ retryFailed: true, force: true });
    });
    expect(onNotice).toHaveBeenCalledWith('รันอัปเดตประจำวันเรียบร้อยแล้ว');
  });
});
