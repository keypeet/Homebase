import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Clock,
  Database,
  FolderKanban,
  HardDrive,
  Pencil,
  RefreshCw,
  RotateCcw,
  Shield,
  Sparkles,
  Trash2,
  UserPlus,
  Users,
  Wrench
} from 'lucide-react';
import {
  EFFORT_LABELS,
  getDefaultEffortForModel,
  getDefaultEffortForProvider,
  getDefaultModelForRole,
  getProviderEfforts,
  getProviderModels,
  getVisibleProviders
} from '../lib/aiCatalog';
import {
  apiCreateVoiceprint,
  apiDeleteContact,
  apiDeleteVoiceprint,
  apiGetNightlyStatus,
  apiListContacts,
  apiListVoiceprints,
  apiRebuildIndex,
  apiRegisterNightlyTask,
  apiRunBackup,
  apiRunNightly,
  apiSmartSync,
  apiUnregisterNightlyTask,
  apiUpsertContact,
  formatErrorMessage,
  getProjectRepoPaths,
  type AiEffortLevel,
  type AiRoleConfig,
  type ContactItem,
  type NightlyStatusResponse,
  type ProjectMeta,
  type VoiceprintItem
} from '../lib/api';
import { flushNoteWrites } from '../lib/noteService';
import { useDocStore } from '../store/docStore';
import { useNotesStore } from '../store/notesStore';
import { useSettingsStore } from '../store/settingsStore';
import type { AccentId, EditorWidthPreset, FontId, ThemeMode } from '../types';
import { ProjectFormModal } from './ProjectFormModal';

type SettingsTab = 'general' | 'ai' | 'sync' | 'meetings' | 'storage' | 'accounts';

interface SettingsViewProps {
  onNotice: (message: string) => void;
}

const TABS: Array<{ id: SettingsTab; label: string }> = [
  { id: 'general', label: 'ทั่วไปและหน้าตา' },
  { id: 'ai', label: 'ผู้ช่วย AI' },
  { id: 'sync', label: 'อัปเดตอัตโนมัติ' },
  { id: 'meetings', label: 'ประชุมและเสียง' },
  { id: 'storage', label: 'ที่เก็บและโน้ต' },
  { id: 'accounts', label: 'เชื่อมต่อบัญชี' }
];

const ACCENTS: Array<{ id: AccentId; label: string; color: string }> = [
  { id: 'indigo', label: 'คราม (Indigo)', color: '#3b4fd8' },
  { id: 'teal', label: 'เขียวน้ำทะเล', color: '#0f766e' },
  { id: 'forest', label: 'เขียวป่า', color: '#2f7a47' },
  { id: 'amber', label: 'อำพัน', color: '#b4690e' },
  { id: 'rose', label: 'กุหลาบ', color: '#be3e5b' },
  { id: 'plum', label: 'พลัม', color: '#7c3aed' },
  { id: 'slate', label: 'เทาหินชนวน', color: '#475569' },
  { id: 'ocean', label: 'ฟ้าน้ำลึก', color: '#0369a1' }
];

const FONTS: Array<{ id: FontId; label: string; family: string }> = [
  { id: 'ibm-plex', label: 'IBM Plex Sans Thai', family: '"IBM Plex Sans Thai", sans-serif' },
  { id: 'sarabun', label: 'Sarabun', family: '"Sarabun", sans-serif' },
  { id: 'noto-sans', label: 'Noto Sans Thai', family: '"Noto Sans Thai", sans-serif' },
  { id: 'noto-serif', label: 'Noto Serif Thai', family: '"Noto Serif Thai", serif' }
];

const AI_ROLES: Array<{ key: 'insights' | 'meetings' | 'knowledge' | 'assistant'; label: string }> = [
  { key: 'insights', label: 'สรุป Insights' },
  { key: 'meetings', label: 'สรุปประชุม' },
  { key: 'knowledge', label: 'ย่อยความรู้' },
  { key: 'assistant', label: 'แชทผู้ช่วย AI ส่วนตัว' }
];

export function SettingsView({ onNotice }: SettingsViewProps) {
  const [activeTab, setActiveTab] = useState<SettingsTab>('general');
  const {
    theme,
    accentColor,
    fontFamily,
    fontSize,
    editorWidth,
    backendSettings,
    cliCache,
    setTheme,
    setAccentColor,
    setFontFamily,
    setFontSize,
    setEditorWidth,
    resetAppearance,
    patchBackendSettings,
    refreshCliCache
  } = useSettingsStore();
  const dataRoot = useNotesStore((s) => s.dataRoot);
  const projects = useNotesStore((s) => s.projects);
  const editProject = useNotesStore((s) => s.editProject);

  const [voiceprints, setVoiceprints] = useState<VoiceprintItem[]>([]);
  const [contacts, setContacts] = useState<ContactItem[]>([]);
  const [newVpName, setNewVpName] = useState('');
  const [newVpNick, setNewVpNick] = useState('');
  const [newVpEmail, setNewVpEmail] = useState('');
  const [newContactName, setNewContactName] = useState('');
  const [newContactNick, setNewContactNick] = useState('');
  const [newContactEmail, setNewContactEmail] = useState('');
  const [backupDest, setBackupDest] = useState('');
  const [watchPath, setWatchPath] = useState('');
  const [watchSourceApp, setWatchSourceApp] = useState('OBS Studio');
  const [busy, setBusy] = useState(false);
  const [editingProject, setEditingProject] = useState<ProjectMeta | null>(null);
  const [savingProject, setSavingProject] = useState(false);
  const [nightlyStatus, setNightlyStatus] = useState<NightlyStatusResponse | null>(null);
  const [scheduleTime, setScheduleTime] = useState('05:00');
  const [runAtLogon, setRunAtLogon] = useState(true);
  const [stepScanRepos, setStepScanRepos] = useState(true);
  const [stepAiInsights, setStepAiInsights] = useState(true);
  const [stepRefreshProfile, setStepRefreshProfile] = useState(true);
  const [stepBackup, setStepBackup] = useState(false);

  const hiddenProjectsCount = projects.filter((p) => p.hidden).length;
  const totalLinkedFolders = projects.reduce(
    (sum, p) => sum + getProjectRepoPaths(p).length,
    0
  );

  useEffect(() => {
    if (backendSettings?.backup?.destination) {
      setBackupDest(backendSettings.backup.destination);
    }
  }, [backendSettings?.backup?.destination]);

  useEffect(() => {
    if (backendSettings?.meetingsWatch?.watchPath !== undefined) {
      setWatchPath(backendSettings.meetingsWatch.watchPath);
    }
    if (backendSettings?.meetingsWatch?.sourceApp) {
      setWatchSourceApp(backendSettings.meetingsWatch.sourceApp);
    }
  }, [backendSettings?.meetingsWatch?.watchPath, backendSettings?.meetingsWatch?.sourceApp]);

  useEffect(() => {
    const sched = backendSettings?.sync?.schedule;
    if (!sched) return;
    if (sched.time) setScheduleTime(sched.time);
    if (sched.runAtLogon !== undefined) setRunAtLogon(Boolean(sched.runAtLogon));
    if (sched.steps) {
      if (sched.steps.scanRepos !== undefined) setStepScanRepos(Boolean(sched.steps.scanRepos));
      if (sched.steps.aiInsights !== undefined) setStepAiInsights(Boolean(sched.steps.aiInsights));
      if (sched.steps.refreshProfile !== undefined) {
        setStepRefreshProfile(Boolean(sched.steps.refreshProfile));
      }
      if (sched.steps.backup !== undefined) setStepBackup(Boolean(sched.steps.backup));
    }
  }, [backendSettings?.sync?.schedule]);

  useEffect(() => {
    if (activeTab === 'meetings') {
      void apiListVoiceprints().then((r) => setVoiceprints(r.voiceprints)).catch(() => {});
    } else if (activeTab === 'accounts') {
      void apiListContacts().then((r) => setContacts(r.contacts)).catch(() => {});
    } else if (activeTab === 'sync') {
      void apiGetNightlyStatus().then(setNightlyStatus).catch(() => {});
    }
  }, [activeTab]);

  const updateAiRole = (
    role: 'insights' | 'meetings' | 'knowledge' | 'assistant',
    patch: Partial<AiRoleConfig>
  ) => {
    const current = backendSettings?.aiDefaults?.[role] ?? {
      provider: 'lms',
      model: '',
      effort: 'medium'
    };
    void patchBackendSettings({
      aiDefaults: { [role]: { ...current, ...patch } }
    }).then(() => onNotice('บันทึกการตั้งค่า AI แล้ว'));
  };

  return (
    <section className="settings-view" aria-label="ตั้งค่า">
      <div className="settings-container">
        <nav className="settings-tabs-bar" role="tablist" aria-label="หมวดการตั้งค่า">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeTab === tab.id}
              className={`settings-tab-btn ${activeTab === tab.id ? 'active' : ''}`}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        {activeTab === 'general' && (
          <>
            <div className="settings-card">
              <h2>ภาพรวมการตั้งค่า</h2>
              <div className="settings-overview-grid">
                <button
                  type="button"
                  className="settings-overview-tile"
                  onClick={() => setActiveTab('ai')}
                >
                  <Sparkles size={18} />
                  <strong>ผู้ช่วย AI</strong>
                  <span className="muted" style={{ fontSize: 12.5 }}>
                    ค่าเริ่มต้น: {backendSettings?.aiDefaults?.insights?.provider || 'lms'}
                    {backendSettings?.aiDefaults?.insights?.model
                      ? ` / ${backendSettings.aiDefaults.insights.model}`
                      : ''}
                  </span>
                </button>
                <button
                  type="button"
                  className="settings-overview-tile"
                  onClick={() => setActiveTab('sync')}
                >
                  <RefreshCw size={18} />
                  <strong>อัปเดตอัตโนมัติ</strong>
                  <span className="muted" style={{ fontSize: 12.5 }}>
                    Change-Only Smart Sync (0 tokens เมื่อไม่เปลี่ยน)
                  </span>
                </button>
                <button
                  type="button"
                  className="settings-overview-tile"
                  onClick={() => setActiveTab('meetings')}
                >
                  <Shield size={18} />
                  <strong>ประชุมและเสียง</strong>
                  <span className="muted" style={{ fontSize: 12.5 }}>
                    ความเป็นส่วนตัว {backendSettings?.privacy?.defaultMeetingVisibility || 'local_only'}
                  </span>
                </button>
                <button
                  type="button"
                  className="settings-overview-tile"
                  onClick={() => setActiveTab('storage')}
                >
                  <HardDrive size={18} />
                  <strong>ที่เก็บและโน้ต</strong>
                  <span className="muted" style={{ fontSize: 12.5 }}>
                    {projects.length} โปรเจค · {dataRoot || 'HomebaseData'}
                  </span>
                </button>
              </div>
            </div>

            <div className="settings-card">
              <h3>โหมดหน้าจอ</h3>
              <div className="settings-capsule-group">
                {(['system', 'light', 'dark'] as ThemeMode[]).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    className={theme === mode ? 'active' : ''}
                    onClick={() => setTheme(mode)}
                  >
                    {mode === 'system' ? 'ตามเครื่อง' : mode === 'light' ? 'สว่าง' : 'มืด'}
                  </button>
                ))}
              </div>

              <h3>ความกว้างพื้นที่เขียนโน้ตเริ่มต้น</h3>
              <div className="settings-capsule-group">
                {(['narrow', 'wide', 'full'] as EditorWidthPreset[]).map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    className={editorWidth === preset ? 'active' : ''}
                    onClick={() => setEditorWidth(preset)}
                  >
                    {preset === 'narrow'
                      ? 'พอดีอ่าน (760px)'
                      : preset === 'wide'
                        ? 'กว้าง (1040px)'
                        : 'เต็มจอ (100%)'}
                  </button>
                ))}
              </div>
            </div>

            <div className="settings-card">
              <div className="settings-row">
                <h2>สไตล์ของคุณ</h2>
                <button
                  type="button"
                  className="v5-btn"
                  onClick={() => {
                    resetAppearance();
                    onNotice('รีเซ็ตสไตล์เริ่มต้นแล้ว');
                  }}
                >
                  <RotateCcw size={13} /> รีเซ็ตเริ่มต้น
                </button>
              </div>

              <h3>สีหลัก (8 สี)</h3>
              <div className="accent-grid">
                {ACCENTS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`accent-swatch-btn ${accentColor === item.id ? 'active' : ''}`}
                    onClick={() => setAccentColor(item.id)}
                  >
                    <span className="accent-dot" style={{ background: item.color }} />
                    <span>{item.label}</span>
                  </button>
                ))}
              </div>

              <h3>แบบอักษร (4 ฟอนต์)</h3>
              <div className="font-grid">
                {FONTS.map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    className={`font-card-btn ${fontFamily === f.id ? 'active' : ''}`}
                    style={{ fontFamily: f.family }}
                    onClick={() => setFontFamily(f.id)}
                  >
                    <span className="font-aa">Aa กข</span>
                    <span style={{ fontSize: 12.5 }}>{f.label}</span>
                  </button>
                ))}
              </div>

              <div className="settings-row">
                <h3>ขนาดตัวอักษร ({fontSize}px)</h3>
                <input
                  type="range"
                  min={13}
                  max={17}
                  step={1}
                  value={fontSize}
                  onChange={(e) => setFontSize(Number(e.target.value))}
                />
              </div>

              <div className="live-preview-box">
                <strong style={{ color: 'var(--accent-ink)' }}>ตัวอย่างหน้าตาสด (Live Preview)</strong>
                <span>
                  ข้อความตัวอย่างใน Homebase — ปรับสี ฟอนต์ และขนาดตัวอักษรได้ทันทีโดยบันทึกไว้ใน{' '}
                  <code>settings.json</code>
                </span>
              </div>
            </div>
          </>
        )}

        {activeTab === 'ai' && (
          <div className="settings-card">
            <div className="settings-row">
              <div>
                <h2>ผู้ช่วย AI และโมเดลแต่ละหน้าที่</h2>
                <span className="muted" style={{ fontSize: 13 }}>
                  ค่าเริ่มต้นเป็น Local (LM Studio ฟรีในเครื่อง) — เลือกสลับค่าย CLI แยกตามหน้าที่ได้อิสระ
                </span>
              </div>
              <button
                type="button"
                className="v5-btn primary"
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  void refreshCliCache()
                    .then(() => onNotice('อัปเดตรายการ CLI แล้ว'))
                    .finally(() => setBusy(false));
                }}
              >
                <RefreshCw size={14} /> อัปเดตรายการโมเดลทุก CLI
              </button>
            </div>

            {cliCache && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {Object.values(cliCache.clis)
                  .filter((cli) => !cli.hidden)
                  .map((cli) => (
                    <span
                      key={cli.name}
                      className="rail-count"
                      style={{
                        background: cli.available ? 'var(--ok-soft)' : 'var(--surface-3)',
                        color: cli.available ? 'var(--ok)' : 'var(--ink-3)'
                      }}
                    >
                      {cli.label}: {cli.available ? 'พร้อมใช้' : 'ไม่พบใน PATH'}
                    </span>
                  ))}
              </div>
            )}

            {AI_ROLES.map((role) => {
              const cfg = backendSettings?.aiDefaults?.[role.key] ?? {
                provider: 'lms',
                model: '',
                effort: 'medium' as AiEffortLevel
              };
              const providerOptions = getVisibleProviders(cfg.provider, cliCache);
              const modelOptions = getProviderModels(cfg.provider, cliCache, cfg.model);
              const selectedModel = modelOptions.some((m) => m.id === cfg.model)
                ? cfg.model
                : getDefaultModelForRole(cfg.provider, role.key, cliCache);
              const effortOptions = getProviderEfforts(cfg.provider, cliCache);
              const selectedEffort = effortOptions.includes(cfg.effort)
                ? cfg.effort
                : getDefaultEffortForProvider(cfg.provider, cfg.effort, cliCache, selectedModel);

              return (
                <div
                  key={role.key}
                  className="settings-row"
                  style={{
                    padding: '10px 12px',
                    borderRadius: 'var(--r)',
                    border: '1px solid var(--rule)',
                    background: 'var(--surface-2)'
                  }}
                >
                  <strong style={{ minWidth: 160, fontSize: 13.5 }}>{role.label}</strong>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    <select
                      className="settings-select"
                      aria-label={`ค่าย AI สำหรับ${role.label}`}
                      value={cfg.provider}
                      onChange={(e) => {
                        const nextProvider = e.target.value;
                        const nextModel = getDefaultModelForRole(nextProvider, role.key, cliCache);
                        updateAiRole(role.key, {
                          provider: nextProvider,
                          model: nextModel,
                          effort: getDefaultEffortForProvider(
                            nextProvider,
                            cfg.effort,
                            cliCache,
                            nextModel
                          )
                        });
                      }}
                    >
                      {providerOptions.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.label}
                        </option>
                      ))}
                    </select>
                    <select
                      className="settings-select"
                      aria-label={`โมเดลสำหรับ${role.label}`}
                      value={selectedModel}
                      onChange={(e) => {
                        const nextModel = e.target.value;
                        const modelEffort = getDefaultEffortForModel(
                          cfg.provider,
                          nextModel,
                          cliCache
                        );
                        updateAiRole(
                          role.key,
                          modelEffort ? { model: nextModel, effort: modelEffort } : { model: nextModel }
                        );
                      }}
                    >
                      {modelOptions.map((m) => (
                        <option key={m.id || '__auto__'} value={m.id}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                    <select
                      className="settings-select"
                      aria-label={`ระดับความลึกสำหรับ${role.label}`}
                      value={effortOptions.length > 0 ? selectedEffort : ''}
                      disabled={effortOptions.length === 0}
                      onChange={(e) =>
                        updateAiRole(role.key, {
                          effort: e.target.value as AiEffortLevel
                        })
                      }
                    >
                      {effortOptions.length === 0 ? (
                        <option value="">—</option>
                      ) : (
                        effortOptions.map((ef) => (
                          <option key={ef} value={ef}>
                            {EFFORT_LABELS[ef]}
                          </option>
                        ))
                      )}
                    </select>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {activeTab === 'sync' && (
          <>
            <div className="settings-card">
              <h2>อัปเดตอัตโนมัติ (Change-Only Smart Sync)</h2>
              <p className="muted" style={{ margin: 0, fontSize: 13.5 }}>
                ระบบตรวจรหัสข้อมูล (<code>source_hash</code>) ของโน้ต ประชุม ความรู้ และโฟลเดอร์งานก่อนสรุปเสมอ
                หากขอบเขตไหนไม่มีการเปลี่ยนแปลงจะข้ามทันทีโดยใช้ 0 tokens (ไม่รวมกระดาษร่างใน <code>scratch/</code>)
              </p>
              <div className="settings-row">
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                  <input
                    type="checkbox"
                    checked={Boolean(backendSettings?.sync?.autoSyncEnabled ?? true)}
                    onChange={(e) => {
                      void patchBackendSettings({
                        sync: { autoSyncEnabled: e.target.checked }
                      }).then(() => onNotice('บันทึกการตั้งค่า Smart Sync แล้ว'));
                    }}
                  />
                  เปิดตรวจ Smart Sync อัตโนมัติเมื่อเปิดหน้า Insights
                </label>
                <button
                  type="button"
                  className="v5-btn"
                  disabled={busy}
                  onClick={() => {
                    setBusy(true);
                    void apiSmartSync({ scope: 'all' })
                      .then((res) => {
                        const synced = res.results.filter((r) => r.status === 'synced').length;
                        const skipped = res.results.filter((r) => r.status === 'skipped').length;
                        onNotice(`Smart Sync: อัปเดต ${synced}, ข้าม ${skipped} ขอบเขต (0 tokens)`);
                      })
                      .finally(() => setBusy(false));
                  }}
                >
                  <RefreshCw size={14} /> รัน Smart Sync ตอนนี้
                </button>
              </div>
            </div>

            <div className="settings-card">
              <div className="settings-row">
                <div>
                  <h2>
                    <Clock size={16} style={{ verticalAlign: '-2px', marginRight: 6 }} />
                    ตารางเวลารันอัตโนมัติ (Daily Schedule)
                  </h2>
                  <span className="muted" style={{ fontSize: 13 }}>
                    ตั้งเวลารันอัปเดตประจำวันบน Windows Task Scheduler (ค่าเริ่มต้น 05:00) —
                    หาก AI ค่ายหลักไม่พร้อม จะไม่แอบสลับค่ายเองและขึ้นแจ้งเตือนให้มารันย้อนหลังได้
                  </span>
                </div>
              </div>

              <div className="settings-row">
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                  <span>เวลาที่รันทุกวัน:</span>
                  <input
                    type="time"
                    aria-label="เวลาที่รันอัตโนมัติ"
                    className="settings-input"
                    value={scheduleTime}
                    onChange={(e) => setScheduleTime(e.target.value)}
                  />
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                  <input
                    type="checkbox"
                    checked={runAtLogon}
                    onChange={(e) => setRunAtLogon(e.target.checked)}
                  />
                  รันย้อนหลังอัตโนมัติเมื่อเปิดเครื่อง/ล็อกอินหากพลาดรอบวันนี้
                </label>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <strong style={{ fontSize: 13.5 }}>เลือกงานที่จะให้ทำในรอบอัตโนมัติ:</strong>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                  <input
                    type="checkbox"
                    checked={stepScanRepos}
                    onChange={(e) => setStepScanRepos(e.target.checked)}
                  />
                  สแกนโฟลเดอร์งานที่ผูกไว้ (<code>git log</code> 30 commits + <code>README.md</code> /{' '}
                  <code>STATE.md</code> / <code>AGENTS.md</code> แบบอ่านอย่างเดียว)
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                  <input
                    type="checkbox"
                    checked={stepAiInsights}
                    onChange={(e) => setStepAiInsights(e.target.checked)}
                  />
                  สรุป Insights ด้วย AI จริง (ใช้ค่ายหลักในแท็บ ผู้ช่วย AI — ถ้าไม่พร้อมจะเตือนให้รันย้อนหลัง)
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                  <input
                    type="checkbox"
                    checked={stepRefreshProfile}
                    onChange={(e) => setStepRefreshProfile(e.target.checked)}
                  />
                  อัปเดต Living Profile &amp; ไทม์ไลน์ความสนใจ
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                  <input
                    type="checkbox"
                    checked={stepBackup}
                    onChange={(e) => setStepBackup(e.target.checked)}
                  />
                  สำรองข้อมูลอัตโนมัติ (Nightly Backup — เมื่อตั้งโฟลเดอร์ปลายทางไว้)
                </label>
              </div>

              <div className="settings-row">
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="v5-btn primary"
                    disabled={busy}
                    onClick={() => {
                      setBusy(true);
                      const stepsPayload = {
                        scanRepos: stepScanRepos,
                        aiInsights: stepAiInsights,
                        refreshProfile: stepRefreshProfile,
                        backup: stepBackup
                      };
                      void patchBackendSettings({
                        sync: {
                          schedule: {
                            enabled: true,
                            time: scheduleTime,
                            runAtLogon,
                            steps: stepsPayload
                          }
                        }
                      })
                        .then(() => apiRegisterNightlyTask({ time: scheduleTime, runAtLogon }))
                        .then((res) => {
                          setNightlyStatus((prev) =>
                            prev ? { ...prev, task: res.task } : prev
                          );
                          onNotice(`บันทึกและตั้งเวลารัน ${scheduleTime} น. แล้ว`);
                        })
                        .catch((err: Error) => onNotice(err.message))
                        .finally(() => setBusy(false));
                    }}
                  >
                    <Clock size={14} /> บันทึก &amp; เปิดตารางเวลา
                  </button>
                  <button
                    type="button"
                    className="v5-btn"
                    disabled={busy}
                    onClick={() => {
                      setBusy(true);
                      void apiRegisterNightlyTask({ time: scheduleTime, runAtLogon })
                        .then((res) => {
                          setNightlyStatus((prev) =>
                            prev ? { ...prev, task: res.task } : prev
                          );
                          onNotice('ซ่อมตารางเวลา Windows Task Scheduler แล้ว');
                        })
                        .catch((err: Error) => onNotice(err.message))
                        .finally(() => setBusy(false));
                    }}
                  >
                    <Wrench size={14} /> ซ่อมตารางเวลา
                  </button>
                  <button
                    type="button"
                    className="v5-btn"
                    disabled={busy}
                    onClick={() => {
                      setBusy(true);
                      void apiUnregisterNightlyTask()
                        .then((res) => {
                          setNightlyStatus((prev) =>
                            prev ? { ...prev, task: res.task } : prev
                          );
                          onNotice('ปิดตารางเวลารันอัตโนมัติแล้ว');
                        })
                        .catch((err: Error) => onNotice(err.message))
                        .finally(() => setBusy(false));
                    }}
                  >
                    ปิดตารางเวลา
                  </button>
                </div>

                <button
                  type="button"
                  className="v5-btn primary"
                  disabled={busy}
                  onClick={() => {
                    setBusy(true);
                    const selectedSteps = [
                      stepScanRepos ? 'scanRepos' : '',
                      stepAiInsights ? 'aiInsights' : '',
                      stepRefreshProfile ? 'refreshProfile' : '',
                      stepBackup ? 'backup' : ''
                    ].filter(Boolean);
                    void apiRunNightly({ steps: selectedSteps, force: false })
                      .then((res) => {
                        setNightlyStatus((prev) =>
                          prev
                            ? { ...prev, health: res.health, logTail: res.logTail }
                            : {
                                health: res.health,
                                task: { supported: true, registered: false },
                                logTail: res.logTail
                              }
                        );
                        onNotice(res.health.message);
                      })
                      .catch((err: Error) => onNotice(err.message))
                      .finally(() => setBusy(false));
                  }}
                >
                  <RefreshCw size={14} /> รันครบชุดตอนนี้
                </button>
              </div>
            </div>

            <div className="settings-card">
              <div className="settings-row">
                <h2>สถานะรอบล่าสุดและการซ่อม (Health &amp; Backfill)</h2>
                <button
                  type="button"
                  className="v5-btn"
                  disabled={busy}
                  onClick={() => {
                    void apiGetNightlyStatus().then(setNightlyStatus).catch(() => {});
                  }}
                >
                  <RefreshCw size={13} /> รีเฟรชสถานะ
                </button>
              </div>

              <div className="settings-row" style={{ fontSize: 13 }}>
                <span>
                  Task Scheduler:{' '}
                  <strong>
                    {nightlyStatus?.task?.registered
                      ? `เปิดอยู่ (${nightlyStatus.task.scheduledTime || scheduleTime} · ${nightlyStatus.task.state || 'Ready'})`
                      : nightlyStatus?.task?.supported === false
                        ? 'รองรับเฉพาะ Windows'
                        : 'ยังไม่ได้ลงทะเบียน'}
                  </strong>
                </span>
                {nightlyStatus?.task?.nextRunTime && (
                  <span className="muted">รอบถัดไป: {nightlyStatus.task.nextRunTime}</span>
                )}
              </div>

              <div className="settings-row" style={{ fontSize: 13 }}>
                <span>
                  ผลรอบล่าสุด:{' '}
                  <strong>{nightlyStatus?.health?.message || 'ยังไม่เคยรันอัตโนมัติ'}</strong>
                </span>
                {nightlyStatus?.health?.finishedAt && (
                  <span className="muted">เมื่อ: {nightlyStatus.health.finishedAt}</span>
                )}
              </div>

              {((nightlyStatus?.health?.pendingAiScopes?.length ?? 0) > 0 ||
                (nightlyStatus?.health?.failedSteps?.length ?? 0) > 0) && (
                <div
                  style={{
                    padding: '10px 12px',
                    borderRadius: 'var(--r)',
                    border: '1px solid var(--warn, #d97706)',
                    background: 'var(--surface-2)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 8
                  }}
                >
                  <div className="settings-row">
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                      <AlertTriangle size={15} />
                      <strong>พบขั้นที่ยังไม่ได้รัน / รอซ่อมย้อนหลัง</strong>
                    </span>
                    <button
                      type="button"
                      className="v5-btn primary"
                      disabled={busy}
                      onClick={() => {
                        setBusy(true);
                        void apiRunNightly({ retryFailed: true, force: true })
                          .then((res) => {
                            setNightlyStatus((prev) =>
                              prev
                                ? { ...prev, health: res.health, logTail: res.logTail }
                                : {
                                    health: res.health,
                                    task: { supported: true, registered: false },
                                    logTail: res.logTail
                                  }
                            );
                            onNotice(res.health.message);
                          })
                          .catch((err: Error) => onNotice(err.message))
                          .finally(() => setBusy(false));
                      }}
                    >
                      <Wrench size={13} /> ซ่อม / รันย้อนหลัง
                    </button>
                  </div>
                  {(nightlyStatus?.health?.pendingAiScopes || []).map((item) => (
                    <div key={item.scope} className="muted" style={{ fontSize: 12.5 }}>
                      • <code>{item.scope}</code>: {item.error}
                    </div>
                  ))}
                </div>
              )}

              {nightlyStatus?.logTail && (
                <details>
                  <summary className="muted" style={{ fontSize: 12.5, cursor: 'pointer' }}>
                    ดู Log รอบล่าสุด
                  </summary>
                  <pre
                    style={{
                      margin: '8px 0 0',
                      padding: 10,
                      borderRadius: 'var(--r)',
                      background: 'var(--surface-2)',
                      fontSize: 11.5,
                      overflowX: 'auto'
                    }}
                  >
                    {nightlyStatus.logTail}
                  </pre>
                </details>
              )}
            </div>
          </>
        )}

        {activeTab === 'meetings' && (
          <>
            <div className="settings-card">
              <h2>ประชุมและเสียง (Local-First &amp; PDPA)</h2>
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>
                สแตกออฟไลน์ในเครื่อง: <code>Pruksa v2.0</code> +{' '}
                <code>OpenThai 2.0 ASR ONNX FP32</code> + <code>OpenThai 2.1 OCR-Text</code>
              </p>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                <input
                  type="checkbox"
                  checked={(backendSettings?.privacy?.defaultMeetingVisibility ?? 'local_only') === 'local_only'}
                  onChange={(e) => {
                    void patchBackendSettings({
                      privacy: {
                        defaultMeetingVisibility: e.target.checked ? 'local_only' : 'shareable'
                      }
                    }).then(() => onNotice('บันทึกค่าเริ่มต้นความเป็นส่วนตัวแล้ว'));
                  }}
                />
                ตั้งค่าเริ่มต้นประชุมใหม่เป็นเฉพาะในเครื่อง (<code>local_only</code>)
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                <input
                  type="checkbox"
                  checked={Boolean(backendSettings?.privacy?.redactPiiOnCloud ?? true)}
                  onChange={(e) => {
                    void patchBackendSettings({
                      privacy: { redactPiiOnCloud: e.target.checked }
                    }).then(() => onNotice('บันทึกการปิดบังชื่อ/อีเมลแล้ว'));
                  }}
                />
                ปิดบังชื่อและอีเมลอัตโนมัติ (Redact PII) เมื่อส่งออก Cloud CLI
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                <input
                  type="checkbox"
                  checked={Boolean(backendSettings?.privacy?.anonymousMode ?? false)}
                  onChange={(e) => {
                    void patchBackendSettings({
                      privacy: { anonymousMode: e.target.checked }
                    }).then(() => onNotice('บันทึกโหมด Anonymous แล้ว'));
                  }}
                />
                โหมดไม่ระบุตัวตน (Anonymous Mode — ใช้รหัส Speaker แทนชื่อจริง)
              </label>
            </div>

            <div className="settings-card">
              <h3>ตัวเฝ้าไฟล์อัดหน้าจอ (OBS / Watch Folder สำหรับ Plan 2.5)</h3>
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>
                วิดีโอที่ผูกกับประชุมต้องอยู่ในโฟลเดอร์นี้ (เว้นว่าง = โฟลเดอร์ Videos ของเครื่อง)
                แอปเปิดไฟล์จากที่เดิม ไม่คัดลอกไฟล์
              </p>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5 }}>
                <input
                  type="checkbox"
                  checked={Boolean(backendSettings?.meetingsWatch?.enabled ?? false)}
                  onChange={(e) => {
                    void patchBackendSettings({
                      meetingsWatch: { enabled: e.target.checked }
                    }).then(() => onNotice('บันทึกสถานะ Watch Folder แล้ว'));
                  }}
                />
                เปิดตรวจโฟลเดอร์ไฟล์อัดใหม่เข้า <code>general/meetings/inbox/</code> อัตโนมัติ
              </label>
              <div className="settings-row">
                <input
                  className="settings-input"
                  style={{ flex: 1 }}
                  placeholder="โฟลเดอร์เก็บไฟล์อัด เช่น C:\\Users\\KeyPe\\Videos"
                  value={watchPath}
                  onChange={(e) => setWatchPath(e.target.value)}
                />
                <select
                  className="settings-select"
                  value={watchSourceApp}
                  onChange={(e) => setWatchSourceApp(e.target.value)}
                >
                  <option value="OBS Studio">OBS Studio</option>
                  <option value="Windows Sound Recorder">Windows Sound Recorder</option>
                  <option value="Custom Folder">Custom Folder</option>
                </select>
                <button
                  type="button"
                  className="v5-btn"
                  onClick={() => {
                    void patchBackendSettings({
                      meetingsWatch: {
                        watchPath: watchPath.trim(),
                        sourceApp: watchSourceApp
                      }
                    }).then(() => onNotice('บันทึก Watch Folder แล้ว'));
                  }}
                >
                  บันทึก Watch Folder
                </button>
              </div>
            </div>

            <div className="settings-card">
              <h3>คลังจำเสียงผู้พูด (Voiceprint Directory — เก็บเฉพาะ Embedding)</h3>
              <form
                className="settings-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!newVpName.trim()) return;
                  void apiCreateVoiceprint({
                    name: newVpName.trim(),
                    nickname: newVpNick.trim(),
                    email: newVpEmail.trim(),
                    embedding: []
                  }).then((vp) => {
                    setVoiceprints((prev) => [...prev, vp]);
                    setNewVpName('');
                    setNewVpNick('');
                    setNewVpEmail('');
                    onNotice(`เพิ่มผู้พูด ${vp.name} แล้ว`);
                  });
                }}
              >
                <input
                  className="settings-input"
                  placeholder="ชื่อผู้พูด…"
                  value={newVpName}
                  onChange={(e) => setNewVpName(e.target.value)}
                />
                <input
                  className="settings-input"
                  placeholder="ชื่อเล่น…"
                  value={newVpNick}
                  onChange={(e) => setNewVpNick(e.target.value)}
                />
                <input
                  className="settings-input"
                  placeholder="อีเมล…"
                  value={newVpEmail}
                  onChange={(e) => setNewVpEmail(e.target.value)}
                />
                <button type="submit" className="v5-btn primary">
                  <UserPlus size={14} /> เพิ่มผู้พูด
                </button>
              </form>

              {voiceprints.length === 0 ? (
                <p className="muted" style={{ fontSize: 13, margin: 0 }}>
                  ยังไม่มีโปรไฟล์เสียงใน <code>shared/voiceprints/</code>
                </p>
              ) : (
                voiceprints.map((vp) => (
                  <div
                    key={vp.id}
                    className="settings-row"
                    style={{
                      padding: '8px 12px',
                      borderRadius: 'var(--r)',
                      border: '1px solid var(--rule)',
                      background: 'var(--surface-2)'
                    }}
                  >
                    <div>
                      <strong>{vp.name}</strong>
                      {vp.nickname ? ` (${vp.nickname})` : ''}
                      {vp.email ? <span className="muted"> · {vp.email}</span> : null}
                    </div>
                    <button
                      type="button"
                      className="v5-btn danger"
                      onClick={() => {
                        void apiDeleteVoiceprint(vp.id).then(() => {
                          setVoiceprints((prev) => prev.filter((item) => item.id !== vp.id));
                          onNotice(`ลบเสียง ${vp.name} (Forget Speaker) แล้ว`);
                        });
                      }}
                    >
                      <Trash2 size={13} /> Forget Speaker
                    </button>
                  </div>
                ))
              )}
            </div>
          </>
        )}

        {activeTab === 'storage' && (
          <>
            <div className="settings-card">
              <div className="settings-row">
                <div>
                  <h2>
                    <FolderKanban size={16} style={{ verticalAlign: '-2px', marginRight: 6 }} />
                    โปรเจคและโฟลเดอร์ที่เชื่อมไว้
                  </h2>
                  <span className="muted" style={{ fontSize: 13 }}>
                    ทั้งหมด {projects.length} โปรเจค
                    {hiddenProjectsCount > 0 ? ` (ซ่อนอยู่ ${hiddenProjectsCount})` : ''} · เชื่อมโฟลเดอร์ทั้งหมด{' '}
                    {totalLinkedFolders} โฟลเดอร์
                  </span>
                </div>
              </div>

              {projects.length === 0 ? (
                <p className="muted" style={{ fontSize: 13, margin: 0 }}>
                  ยังไม่มีโปรเจค
                </p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {projects.map((project) => {
                    const folders = getProjectRepoPaths(project);
                    return (
                      <div
                        key={project.slug}
                        style={{
                          padding: '10px 12px',
                          borderRadius: 'var(--r)',
                          border: '1px solid var(--rule)',
                          background: 'var(--surface-2)',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 6
                        }}
                      >
                        <div className="settings-row">
                          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                            <strong>{project.name}</strong>
                            {project.hidden && (
                              <span
                                className="rail-count"
                                style={{ background: 'var(--surface-3)', color: 'var(--ink-3)' }}
                              >
                                ซ่อนอยู่
                              </span>
                            )}
                            <span className="muted" style={{ fontSize: 12.5 }}>
                              {folders.length} โฟลเดอร์ · {project.notes.length} โน้ต
                            </span>
                          </div>
                          <button
                            type="button"
                            className="v5-btn"
                            aria-label={`แก้ไขโปรเจค ${project.name}`}
                            onClick={() => setEditingProject(project)}
                          >
                            <Pencil size={13} /> แก้ไข
                          </button>
                        </div>

                        {folders.length === 0 ? (
                          <span className="muted" style={{ fontSize: 12.5 }}>
                            ยังไม่ได้เชื่อมโฟลเดอร์
                          </span>
                        ) : (
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                            {folders.map((folder) => (
                              <code key={folder} style={{ fontSize: 12.5, wordBreak: 'break-all' }}>
                                {folder}
                              </code>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="settings-card">
              <h2>ที่เก็บข้อมูล, สำรองข้อมูล และดัชนีค้นหา</h2>
              <div className="settings-row">
                <span style={{ fontSize: 13.5 }}>โฟลเดอร์หลัก (Source of Truth):</span>
                <code>{dataRoot || 'C:\\Users\\KeyPe\\HomebaseData'}</code>
              </div>

              <div className="v5-field">
                <label htmlFor="backup-dest-input">โฟลเดอร์ปลายทาง Nightly Backup (เก็บ 7 วัน / 4 สัปดาห์, ข้าม SQLite และไฟล์วิดีโอใหญ่)</label>
                <div className="settings-row">
                  <input
                    id="backup-dest-input"
                    className="settings-input"
                    style={{ flex: 1 }}
                    placeholder="เช่น D:\\Backups\\Homebase"
                    value={backupDest}
                    onChange={(e) => setBackupDest(e.target.value)}
                  />
                  <button
                    type="button"
                    className="v5-btn"
                    onClick={() => {
                      void patchBackendSettings({
                        backup: { destination: backupDest.trim() }
                      }).then(() => onNotice('บันทึกปลายทางสำรองข้อมูลแล้ว'));
                    }}
                  >
                    บันทึกปลายทาง
                  </button>
                  <button
                    type="button"
                    className="v5-btn primary"
                    disabled={busy || !backupDest.trim()}
                    onClick={() => {
                      setBusy(true);
                      void apiRunBackup({ destination: backupDest.trim() })
                        .then((res) =>
                          onNotice(`สำรองแล้ว ${res.backedUpFiles} ไฟล์ (ข้าม ${res.skippedFiles} ไฟล์)`)
                        )
                        .catch((err: Error) => onNotice(err.message))
                        .finally(() => setBusy(false));
                    }}
                  >
                    สำรองข้อมูลตอนนี้
                  </button>
                </div>
              </div>

              <div className="settings-row" style={{ paddingTop: 8, borderTop: '1px solid var(--rule)' }}>
                <div>
                  <strong>สร้างดัชนีค้นหาใหม่จากดิสก์ (<code>homebase.sqlite</code>)</strong>
                  <div className="muted" style={{ fontSize: 12.5 }}>
                    ลบและสร้าง SQLite FTS5 + WordSeg ใหม่ทั้งหมดจากไฟล์ .md บนดิสก์ 100%
                  </div>
                </div>
                <button
                  type="button"
                  className="v5-btn"
                  disabled={busy}
                  onClick={() => {
                    setBusy(true);
                    void apiRebuildIndex()
                      .then((res) => onNotice(`สร้างดัชนีใหม่แล้ว (${res.indexedNotes} โน้ต)`))
                      .finally(() => setBusy(false));
                  }}
                >
                  <Database size={14} /> Rebuild Search Index
                </button>
              </div>
            </div>
          </>
        )}

        {activeTab === 'accounts' && (
          <>
            <div className="settings-card">
              <h2>
                <Users size={16} style={{ verticalAlign: '-2px', marginRight: 6 }} />
                รายชื่อผู้ติดต่อในเครื่อง (<code>shared/contacts.json</code>)
              </h2>
              <form
                className="settings-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!newContactName.trim() && !newContactEmail.trim()) return;
                  void apiUpsertContact({
                    name: newContactName.trim(),
                    nickname: newContactNick.trim(),
                    email: newContactEmail.trim()
                  }).then((c) => {
                    setContacts((prev) => [...prev, c]);
                    setNewContactName('');
                    setNewContactNick('');
                    setNewContactEmail('');
                    onNotice('เพิ่มรายชื่อผู้ติดต่อแล้ว');
                  });
                }}
              >
                <input
                  className="settings-input"
                  placeholder="ชื่อ…"
                  value={newContactName}
                  onChange={(e) => setNewContactName(e.target.value)}
                />
                <input
                  className="settings-input"
                  placeholder="ชื่อเล่น…"
                  value={newContactNick}
                  onChange={(e) => setNewContactNick(e.target.value)}
                />
                <input
                  className="settings-input"
                  placeholder="อีเมล…"
                  value={newContactEmail}
                  onChange={(e) => setNewContactEmail(e.target.value)}
                />
                <button type="submit" className="v5-btn primary">
                  <UserPlus size={14} /> เพิ่มรายชื่อ
                </button>
              </form>

              {contacts.length === 0 ? (
                <p className="muted" style={{ fontSize: 13, margin: 0 }}>
                  ยังไม่มีรายชื่อผู้ติดต่อในเครื่อง
                </p>
              ) : (
                contacts.map((c) => (
                  <div
                    key={c.id}
                    className="settings-row"
                    style={{
                      padding: '8px 12px',
                      borderRadius: 'var(--r)',
                      border: '1px solid var(--rule)',
                      background: 'var(--surface-2)'
                    }}
                  >
                    <div>
                      <strong>{c.name || c.email}</strong>
                      {c.nickname ? ` (${c.nickname})` : ''}
                      {c.email && c.name ? <span className="muted"> · {c.email}</span> : null}
                    </div>
                    <button
                      type="button"
                      className="note-mini-icon-btn"
                      title="ลบรายชื่อ"
                      onClick={() => {
                        void apiDeleteContact(c.id).then(() => {
                          setContacts((prev) => prev.filter((item) => item.id !== c.id));
                          onNotice('ลบรายชื่อแล้ว');
                        });
                      }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))
              )}
            </div>

            <div className="settings-card">
              <h3>Google Calendar &amp; Contacts (ตัวเลือกเสริม)</h3>
              <p className="muted" style={{ margin: 0, fontSize: 13 }}>
                ไม่บังคับต้องเชื่อมต่อเพื่อใช้งาน Homebase — รายชื่อผู้ติดต่อในเครื่องด้านบนทำงานออฟไลน์ได้ทันที
                (หมายเหตุ: หากเปิดใช้ Google OAuth ในโหมด Testing, Refresh Token จะหมดอายุทุก 7 วัน)
              </p>
            </div>
          </>
        )}
      </div>

      {editingProject && (
        <ProjectFormModal
          key={editingProject.slug}
          mode="edit"
          initialName={editingProject.name}
          initialFolders={getProjectRepoPaths(editingProject)}
          submitting={savingProject}
          onClose={() => setEditingProject(null)}
          onSubmit={async ({ name, repoPaths }) => {
            if (savingProject) return;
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
              console.error('[SettingsView] edit project failed:', err);
              onNotice(formatErrorMessage(err, 'แก้ไขโปรเจคไม่สำเร็จ (อาจมีชื่อซ้ำ)'));
            } finally {
              setSavingProject(false);
            }
          }}
        />
      )}
    </section>
  );
}
