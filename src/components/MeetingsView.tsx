import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Copy,
  Download,
  Edit3,
  History,
  Image as ImageIcon,
  Loader2,
  Lock,
  Mic,
  PanelRightClose,
  PanelRightOpen,
  Play,
  Plus,
  RefreshCw,
  Search,
  Share2,
  Sparkles,
  Trash2,
  UserCheck,
  UserPlus,
  Users,
  Video,
  Volume2,
  Wand2,
  X
} from 'lucide-react';
import {
  apiConfirmInboxMeeting,
  apiCreateMeeting,
  apiCreateVoiceprint,
  apiDeleteMeeting,
  apiDeleteMeetingKeyframe,
  apiDeleteVoiceprint,
  apiDismissInboxMeeting,
  apiFixMeetingTerms,
  apiGetMeeting,
  apiListContacts,
  apiListMeetingHistory,
  apiListMeetings,
  apiListVoiceprints,
  apiRenameMeetingSpeaker,
  apiRerunKeyframeOcr,
  apiScanWatchFolder,
  apiSummarizeMeeting,
  apiUpdateMeeting,
  apiUpdateMeetingTranscript,
  type ContactItem,
  type MeetingHistorySnapshot,
  type MeetingKeyframe,
  type MeetingParticipant,
  type MeetingRecord,
  type VoiceprintItem
} from '../lib/api';
import { useNotesStore } from '../store/notesStore';
import {
  captureFileName,
  copyImageToClipboard,
  MeetingCapturePanel
} from './MeetingCapturePanel';
import { MeetingSpeakersPanel } from './MeetingSpeakersPanel';
import { MeetingTranscribeControl } from './MeetingTranscribeControl';

interface MeetingsViewProps {
  onNotice: (msg: string) => void;
}

const PAGE_SIZE = 20;

export function ocrBadge(kf: MeetingKeyframe): { label: string; tone: 'inbox' | 'local' | 'shareable' } {
  switch (kf.ocrStatus) {
    case 'done':
      if (!kf.ocrText) return { label: 'ไม่พบข้อความ', tone: 'local' };
      return {
        label: kf.ocrEngine === 'typhoon' ? 'อ่านละเอียดแล้ว' : 'อ่านแล้ว',
        tone: 'shareable'
      };
    case 'unavailable':
      return { label: 'ยังไม่ได้ติดตั้งตัวอ่าน', tone: 'inbox' };
    case 'failed':
      return { label: 'อ่านไม่สำเร็จ', tone: 'inbox' };
    default:
      return { label: 'รออ่านข้อความ', tone: 'inbox' };
  }
}

export function MeetingsView({ onNotice }: MeetingsViewProps) {
  const { activeScope, projects, editProject } = useNotesStore();

  const [meetings, setMeetings] = useState<MeetingRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [inboxItems, setInboxItems] = useState<MeetingRecord[]>([]);
  const [brokenItems, setBrokenItems] = useState<MeetingRecord[]>([]);
  const [page, setPage] = useState(0);
  const [searchQuery, setSearchQuery] = useState('');
  const [filterMode, setFilterMode] = useState<'all' | 'local_only' | 'shareable' | 'has_tasks'>('all');
  const [loading, setLoading] = useState(true);

  const [voiceprints, setVoiceprints] = useState<VoiceprintItem[]>([]);
  const [contacts, setContacts] = useState<ContactItem[]>([]);

  // Detail Level 2 state
  const [selectedMeeting, setSelectedMeeting] = useState<MeetingRecord | null>(null);
  const [historySnapshots, setHistorySnapshots] = useState<MeetingHistorySnapshot[]>([]);
  const [showHistory, setShowHistory] = useState(false);
  const [rightWidth, setRightWidth] = useState(360);
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [rightTab, setRightTab] = useState<'summary' | 'slides' | 'speakers'>('summary');
  const [lightboxSlide, setLightboxSlide] = useState<MeetingKeyframe | null>(null);
  const [editingSegIdx, setEditingSegIdx] = useState<number | null>(null);
  const [editingSegText, setEditingSegText] = useState('');
  const [renameSpeakerId, setRenameSpeakerId] = useState<string | null>(null);
  const [renameSpeakerValue, setRenameSpeakerValue] = useState('');
  const [inlineFeedback, setInlineFeedback] = useState('');
  // bumped when the transcript renames a speaker, so the Speakers tab reloads the name
  const [speakersVersion, setSpeakersVersion] = useState(0);
  const [detailedOcrId, setDetailedOcrId] = useState<string | null>(null);
  const [fixingTerms, setFixingTerms] = useState(false);
  const [asrRefreshKey, setAsrRefreshKey] = useState(0);
  const [glossaryOpen, setGlossaryOpen] = useState(false);
  const [glossaryDraft, setGlossaryDraft] = useState('');
  const [savingGlossary, setSavingGlossary] = useState(false);
  const [summarizing, setSummarizing] = useState(false);
  const [scanningWatch, setScanningWatch] = useState(false);
  const [confirmingInbox, setConfirmingInbox] = useState(false);
  const [dismissingId, setDismissingId] = useState<string | null>(null);
  const [inboxTargetSlug, setInboxTargetSlug] = useState('');
  const videoRef = useRef<HTMLVideoElement>(null);

  // Modals
  const [createOpen, setCreateOpen] = useState(false);
  const [voiceModalOpen, setVoiceModalOpen] = useState(false);
  const [newDate, setNewDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [newStartTime, setNewStartTime] = useState('09:30');
  const [newEndTime, setNewEndTime] = useState('10:30');
  const [newTitle, setNewTitle] = useState('');
  const [newVisibility, setNewVisibility] = useState<'local_only' | 'shareable'>('local_only');
  const [selectedParticipants, setSelectedParticipants] = useState<MeetingParticipant[]>([]);
  const [manualParticipantInput, setManualParticipantInput] = useState('');
  const [vpName, setVpName] = useState('');
  const [vpNick, setVpNick] = useState('');

  const loadMeetings = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiListMeetings(activeScope, {
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
        q: searchQuery.trim() || undefined
      });
      setMeetings(res.items || []);
      setTotal(res.total || 0);
      setInboxItems(res.inboxItems || []);
      setBrokenItems(res.brokenItems || []);
    } catch {
      setMeetings([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }, [activeScope, page, searchQuery]);

  const loadSupporting = useCallback(async () => {
    try {
      const [vpRes, cRes] = await Promise.all([apiListVoiceprints(), apiListContacts()]);
      setVoiceprints(vpRes.voiceprints || []);
      setContacts(cRes.contacts || []);
    } catch {
      // ignore if offline
    }
  }, []);

  useEffect(() => {
    setPage(0);
  }, [activeScope, searchQuery]);

  useEffect(() => {
    void loadMeetings();
  }, [loadMeetings]);

  useEffect(() => {
    void loadSupporting();
  }, [loadSupporting]);

  const openMeetingDetail = async (item: MeetingRecord) => {
    if (item.bucket === 'inbox' || item.bucket === 'broken') {
      setSelectedMeeting(item);
      setHistorySnapshots([]);
      return;
    }
    try {
      const full = await apiGetMeeting(item.id);
      setSelectedMeeting(full);
      setRightTab('summary');
      const hist = await apiListMeetingHistory(item.id).catch(() => ({ snapshots: [] }));
      setHistorySnapshots(hist.snapshots || []);
    } catch {
      onNotice('เปิดรายละเอียดประชุมไม่สำเร็จ');
    }
  };

  const filteredMeetings = useMemo(() => {
    return meetings.filter((m) => {
      if (filterMode === 'local_only') return m.visibility === 'local_only';
      if (filterMode === 'shareable') return m.visibility === 'shareable';
      if (filterMode === 'has_tasks') return (m.actionItems || []).some((a) => !a.done);
      return true;
    });
  }, [filterMode, meetings]);

  const openActionCount = useMemo(
    () =>
      meetings.reduce(
        (sum, m) => sum + (m.actionItems || []).filter((a) => !a.done).length,
        0
      ),
    [meetings]
  );

  const handleAddManualParticipants = () => {
    const raw = manualParticipantInput.trim();
    if (!raw) return;
    const tokens = raw.split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean);
    const added: MeetingParticipant[] = tokens.map((tok) => {
      const isEmail = tok.includes('@');
      return isEmail ? { name: tok.split('@')[0], email: tok } : { name: tok };
    });
    setSelectedParticipants((prev) => [...prev, ...added]);
    setManualParticipantInput('');
  };

  const handleCreateMeeting = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetScope = activeScope === 'all' ? 'general' : activeScope;
    try {
      const created = await apiCreateMeeting({
        scope: targetScope,
        date: newDate,
        startTime: newStartTime,
        endTime: newEndTime,
        title: newTitle.trim(),
        visibility: newVisibility,
        participants: selectedParticipants
      });
      setCreateOpen(false);
      setNewTitle('');
      setSelectedParticipants([]);
      onNotice(`สร้างบันทึกประชุม "${created.title}" แล้ว`);
      await loadMeetings();
      setSelectedMeeting(created);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'สร้างประชุมไม่สำเร็จ');
    }
  };

  const handleResizePointerDown = (e: React.PointerEvent) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = rightWidth;
    const onMove = (ev: PointerEvent) => {
      const delta = startX - ev.clientX;
      setRightWidth(Math.min(620, Math.max(280, startW + delta)));
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  };

  const selectedId = selectedMeeting?.id;
  const reloadMeeting = useCallback(async (): Promise<MeetingRecord | null> => {
    if (!selectedId) return null;
    try {
      const full = await apiGetMeeting(selectedId);
      setSelectedMeeting((cur) => (cur?.id === selectedId ? full : cur));
      const hist = await apiListMeetingHistory(selectedId).catch(() => ({ snapshots: [] }));
      setHistorySnapshots(hist.snapshots || []);
      return full;
    } catch {
      onNotice('โหลดข้อความถอดความไม่สำเร็จ');
      return null;
    }
  }, [selectedId, onNotice]);
  const reloadTranscript = useCallback(async () => {
    const full = await reloadMeeting();
    if (full) onNotice(`ถอดเสียงเสร็จ ได้ ${full.segments?.length || 0} ช่วง`);
  }, [reloadMeeting, onNotice]);
  const reloadSpeakers = useCallback(() => void reloadMeeting(), [reloadMeeting]);

  const handleDetailedOcr = async (kf: MeetingKeyframe) => {
    if (!selectedMeeting || !kf.id || detailedOcrId) return;
    setDetailedOcrId(kf.id);
    try {
      const updated = await apiRerunKeyframeOcr(selectedMeeting.id, kf.id, 'typhoon');
      setSelectedMeeting(updated);
      setLightboxSlide((cur) =>
        cur?.id === kf.id
          ? (updated.keyframes || []).find((item) => item.id === kf.id) || cur
          : cur
      );
      onNotice('อ่านละเอียดด้วย Typhoon OCR 2 สำเร็จ');
    } catch (err) {
      onNotice(
        err instanceof Error && err.message
          ? err.message
          : 'อ่านละเอียดไม่สำเร็จ (ตรวจสอบ LM Studio)'
      );
    } finally {
      setDetailedOcrId(null);
    }
  };

  const handleSaveSegment = async (idx: number) => {
    if (!selectedMeeting) return;
    const segments = [...(selectedMeeting.segments || [])];
    segments[idx] = { ...segments[idx], text: editingSegText };
    try {
      const updated = await apiUpdateMeetingTranscript(selectedMeeting.id, segments, 'edit');
      setSelectedMeeting(updated);
      setEditingSegIdx(null);
      setInlineFeedback('บันทึกข้อความและเก็บ snapshot ลง .history/ แล้ว');
      const hist = await apiListMeetingHistory(selectedMeeting.id).catch(() => ({ snapshots: [] }));
      setHistorySnapshots(hist.snapshots || []);
    } catch {
      onNotice('บันทึกข้อความไม่สำเร็จ');
    }
  };

  const handleRenameSpeaker = async (oldSpeakerId: string) => {
    if (!selectedMeeting || !renameSpeakerValue.trim()) return;
    try {
      const updated = await apiRenameMeetingSpeaker(
        selectedMeeting.id,
        oldSpeakerId,
        renameSpeakerValue.trim()
      );
      setSelectedMeeting(updated);
      setRenameSpeakerId(null);
      setRenameSpeakerValue('');
      setInlineFeedback('เปลี่ยนชื่อผู้พูดและบันทึก snapshot แล้ว');
      setSpeakersVersion((v) => v + 1);
      const hist = await apiListMeetingHistory(selectedMeeting.id).catch(() => ({ snapshots: [] }));
      setHistorySnapshots(hist.snapshots || []);
    } catch {
      onNotice('เปลี่ยนชื่อผู้พูดไม่สำเร็จ');
    }
  };

  const handleScanWatchFolder = async () => {
    if (scanningWatch) return;
    setScanningWatch(true);
    try {
      const res = await apiScanWatchFolder();
      await loadMeetings();
      if (res.warning) {
        onNotice(res.warning);
      } else if (res.ingested.length > 0 || res.broken.length > 0) {
        onNotice(
          `พบไฟล์ใหม่ ${res.ingested.length} รายการ${res.broken.length ? ` (เสีย ${res.broken.length})` : ''}`
        );
      } else {
        onNotice('ไม่พบไฟล์อัดใหม่ในโฟลเดอร์');
      }
    } catch {
      onNotice('สแกนโฟลเดอร์อัดไม่สำเร็จ');
    } finally {
      setScanningWatch(false);
    }
  };

  const handleDismissInbox = async (meeting: MeetingRecord) => {
    if (dismissingId) return;
    setDismissingId(meeting.id);
    try {
      await apiDismissInboxMeeting(meeting.id);
      if (selectedMeeting?.id === meeting.id) {
        setSelectedMeeting(null);
      }
      await loadMeetings();
      onNotice('ซ่อนไฟล์นี้แล้ว — จะไม่แสดงในการสแกนครั้งถัดไป');
    } catch {
      onNotice('ซ่อนไฟล์ไม่สำเร็จ');
    } finally {
      setDismissingId(null);
    }
  };

  // ---------- Level 2: Detail View ----------
  if (selectedMeeting) {
    const keyframes = selectedMeeting.keyframes || [];
    const hasSlides = keyframes.length > 0;
    const hasVideo = !!selectedMeeting.videoPath;
    const visibleProjects = projects.filter((p) => !p.hidden);
    const effectiveInboxSlug = inboxTargetSlug || visibleProjects[0]?.slug || '';
    const projectSlug = selectedMeeting.scope.startsWith('project:')
      ? selectedMeeting.scope.slice('project:'.length)
      : null;
    const currentProject = projectSlug ? projects.find((p) => p.slug === projectSlug) : undefined;

    const handleConfirmInbox = async (targetScope: string) => {
      if (confirmingInbox) return;
      setConfirmingInbox(true);
      try {
        const res = await apiConfirmInboxMeeting(selectedMeeting.id, targetScope);
        setSelectedMeeting(res.meeting);
        void loadMeetings();
        onNotice(
          targetScope === 'general'
            ? 'ย้ายเข้าทั่วไป (General) แล้ว'
            : 'ยืนยันย้ายเข้าโปรเจคแล้ว'
        );
      } catch {
        onNotice('ยืนยันย้ายไฟล์อัดไม่สำเร็จ');
      } finally {
        setConfirmingInbox(false);
      }
    };

    const handleFixTerms = async () => {
      if (fixingTerms) return;
      setFixingTerms(true);
      try {
        const res = await apiFixMeetingTerms(selectedMeeting.id);
        setSelectedMeeting(res.meeting);
        setAsrRefreshKey((k) => k + 1);
        const hist = await apiListMeetingHistory(selectedMeeting.id).catch(() => ({ snapshots: [] }));
        setHistorySnapshots(hist.snapshots || []);
        onNotice(
          res.edits > 0
            ? `แก้ศัพท์แล้ว ${res.edits} จุด`
            : 'ไม่พบคำศัพท์ที่ต้องแก้เพิ่ม'
        );
      } catch {
        onNotice('แก้ศัพท์ไม่สำเร็จ');
      } finally {
        setFixingTerms(false);
      }
    };

    const handleSaveGlossary = async () => {
      if (!projectSlug || savingGlossary) return;
      setSavingGlossary(true);
      try {
        const seen = new Set<string>();
        const list: string[] = [];
        for (const raw of glossaryDraft.split(/[\n,]+/)) {
          const item = raw.trim();
          const key = item.toLowerCase();
          if (item && !seen.has(key)) {
            seen.add(key);
            list.push(item);
          }
        }
        await editProject(projectSlug, { glossary: list });
        setGlossaryOpen(false);
        onNotice('บันทึกคำศัพท์โปรเจคแล้ว กด "แก้ศัพท์" เพื่ออัปเดตข้อความได้เลย');
      } catch {
        onNotice('บันทึกคำศัพท์โปรเจคไม่สำเร็จ');
      } finally {
        setSavingGlossary(false);
      }
    };

    const hasSummarizableContent =
      (selectedMeeting.segments?.length || 0) > 0 ||
      keyframes.some((kf) => Boolean(kf.ocrText?.trim()));

    const handleSummarize = async () => {
      if (summarizing || !hasSummarizableContent) return;
      setSummarizing(true);
      try {
        const updated = await apiSummarizeMeeting(selectedMeeting.id);
        setSelectedMeeting(updated);
        onNotice('สรุปประชุมและสกัดงานค้างแล้ว');
      } catch (err) {
        onNotice(
          err instanceof Error && err.message ? err.message : 'สรุปประชุมไม่สำเร็จ'
        );
      } finally {
        setSummarizing(false);
      }
    };

    const handleToggleActionItem = async (idx: number) => {
      const items = [...(selectedMeeting.actionItems || [])];
      if (!items[idx]) return;
      items[idx] = { ...items[idx], done: !items[idx].done };
      try {
        const updated = await apiUpdateMeeting(selectedMeeting.id, { actionItems: items });
        setSelectedMeeting(updated);
        setInlineFeedback(
          items[idx].done ? 'ติ๊กงานค้างเสร็จแล้ว' : 'เปิดงานค้างกลับมาแล้ว'
        );
      } catch {
        onNotice('อัปเดตสถานะงานค้างไม่สำเร็จ');
      }
    };

    const seekVideo = (sec: number) => {
      const video = videoRef.current;
      if (!video) return;
      video.currentTime = sec;
      video.scrollIntoView({ behavior: 'smooth', block: 'center' });
    };
    const isInbox = selectedMeeting.bucket === 'inbox';

    return (
      <div className="v5-scroll-page" data-testid="meeting-detail-view">
        <div className="meetings-detail-topbar">
          <button
            type="button"
            className="v5-btn"
            onClick={() => {
              setSelectedMeeting(null);
              setInlineFeedback('');
              setGlossaryOpen(false);
              void loadMeetings();
            }}
          >
            <ArrowLeft size={14} /> กลับหน้ารวมประชุม
          </button>

          <div className="meetings-detail-meta">
            <h2 style={{ margin: 0, fontSize: 16 }}>{selectedMeeting.title}</h2>
            <span className="muted" style={{ fontSize: 12.5 }}>
              {selectedMeeting.date} {selectedMeeting.startTime}
              {selectedMeeting.endTime ? `–${selectedMeeting.endTime}` : ''}
            </span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {isInbox ? (
              <span className="meeting-badge inbox">ยังไม่ระบุโปรเจค</span>
            ) : (
              <button
                type="button"
                className={`meeting-badge ${selectedMeeting.visibility === 'shareable' ? 'shareable' : 'local'}`}
                onClick={() => {
                  const nextVis =
                    selectedMeeting.visibility === 'local_only' ? 'shareable' : 'local_only';
                  void apiUpdateMeeting(selectedMeeting.id, { visibility: nextVis }).then((u) => {
                    setSelectedMeeting(u);
                    setInlineFeedback(
                      nextVis === 'local_only'
                        ? 'ตั้งเป็น local_only (ไม่ส่งออก Cloud CLI)'
                        : 'ตั้งเป็น shareable แล้ว'
                    );
                  });
                }}
              >
                {selectedMeeting.visibility === 'local_only' ? (
                  <>
                    <Lock size={12} /> local_only
                  </>
                ) : (
                  <>
                    <Share2 size={12} /> shareable
                  </>
                )}
              </button>
            )}

            <button
              type="button"
              className="v5-btn"
              onClick={() => setRightCollapsed((c) => !c)}
            >
              {rightCollapsed ? <PanelRightOpen size={14} /> : <PanelRightClose size={14} />}
              {rightCollapsed ? 'เปิดแถบสรุป' : 'ซ่อนแถบสรุป'}
            </button>

            {!isInbox && (
              <button
                type="button"
                className="v5-btn danger"
                onClick={() => {
                  void apiDeleteMeeting(selectedMeeting.id).then(() => {
                    setSelectedMeeting(null);
                    onNotice('ลบบันทึกประชุมแล้ว');
                    void loadMeetings();
                  });
                }}
              >
                <Trash2 size={14} /> ลบ
              </button>
            )}
          </div>
        </div>

        {inlineFeedback && <div className="meetings-inline-feedback">{inlineFeedback}</div>}

        {isInbox && (
          <div className="meetings-inbox-confirm-bar">
            <div>
              <strong>ไฟล์อัดใหม่รอยืนยัน ({selectedMeeting.id})</strong>
              <div className="muted" style={{ fontSize: 12.5 }}>
                หลักฐานจากไฟล์ใน <code>general/meetings/inbox/</code> — เลือกปลายทางแล้วกดยืนยันเพื่อย้าย
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              {visibleProjects.length > 0 && (
                <>
                  <select
                    className="settings-input"
                    style={{ height: 32, minWidth: 160 }}
                    aria-label="เลือกโปรเจคปลายทาง"
                    value={effectiveInboxSlug}
                    onChange={(e) => setInboxTargetSlug(e.target.value)}
                  >
                    {visibleProjects.map((p) => (
                      <option key={p.slug} value={p.slug}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="v5-btn primary"
                    disabled={confirmingInbox || !effectiveInboxSlug}
                    onClick={() => void handleConfirmInbox(`project:${effectiveInboxSlug}`)}
                  >
                    {confirmingInbox ? 'กำลังย้าย…' : 'ยืนยันเข้าโปรเจค'}
                  </button>
                </>
              )}
              <button
                type="button"
                className="v5-btn"
                disabled={confirmingInbox}
                onClick={() => void handleConfirmInbox('general')}
              >
                เก็บในทั่วไป
              </button>
              <button
                type="button"
                className="v5-btn"
                onClick={() => setSelectedMeeting(null)}
              >
                เก็บไว้ในกล่องรับก่อน
              </button>
              <button
                type="button"
                className="v5-btn danger"
                disabled={confirmingInbox || dismissingId === selectedMeeting.id}
                title="ไฟล์นี้ไม่เกี่ยวข้อง — คืนไฟล์เดิมและไม่สแกนซ้ำอีก"
                onClick={() => void handleDismissInbox(selectedMeeting)}
              >
                <X size={14} /> ไม่เกี่ยวข้อง (ไม่ต้องแสดงอีก)
              </button>
            </div>
          </div>
        )}

        {selectedMeeting.errorState && (
          <div className="meetings-error-card">
            <AlertTriangle size={16} />
            <div style={{ flex: 1 }}>
              <strong>{selectedMeeting.errorState.message}</strong>
              {selectedMeeting.errorState.detail && (
                <div className="muted" style={{ fontSize: 12.5 }}>
                  {selectedMeeting.errorState.detail}
                </div>
              )}
            </div>
            {selectedMeeting.errorState.canResume && (
              <button
                type="button"
                className="v5-btn primary"
                onClick={() => onNotice('พร้อม Resume ASR จากจุดล่าสุดใน Phase 2')}
              >
                <RefreshCw size={13} /> ทำต่อจากจุดเดิม
              </button>
            )}
          </div>
        )}

        <MeetingCapturePanel
          key={selectedMeeting.id}
          meeting={selectedMeeting}
          videoRef={videoRef}
          onMeetingChange={setSelectedMeeting}
          onNotice={onNotice}
        />

        {/* Audio-Only vs Keyframes 16:9 Strip (a linked video plays its own audio) */}
        {!hasSlides && hasVideo ? null : !hasSlides ? (
          <div className="meetings-audio-bar" data-testid="audio-only-player">
            <Volume2 size={16} />
            <div style={{ flex: 1 }}>
              <strong style={{ fontSize: 13.5 }}>โหมดเสียงล้วน (Audio-Only)</strong>
              <div className="muted" style={{ fontSize: 12 }}>
                ไม่มีสไลด์ในบันทึกนี้ — ซ่อนแถบ Keyframes 16:9 อัตโนมัติ
              </div>
            </div>
            {selectedMeeting.audioUrl ? (
              <audio controls src={selectedMeeting.audioUrl} style={{ height: 32 }} />
            ) : (
              <span className="muted" style={{ fontSize: 12 }}>รอไฟล์เสียง / ASR Phase 2</span>
            )}
          </div>
        ) : (
          <div className="meetings-keyframes-strip" data-testid="keyframes-strip">
            {keyframes.map((kf, idx) => (
              <div key={kf.id || idx} className="keyframe-thumb-card">
                <button
                  type="button"
                  className="keyframe-16x9"
                  title="ดูภาพขนาดใหญ่"
                  onClick={() => setLightboxSlide(kf)}
                >
                  {kf.imageUrl ? (
                    <img src={kf.imageUrl} alt={kf.caption || `สไลด์ ${idx + 1}`} />
                  ) : (
                    <ImageIcon size={20} />
                  )}
                </button>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                  <span className="muted" style={{ fontSize: 11.5 }}>
                    {kf.timestamp || `#${idx + 1}`} {kf.caption ? `· ${kf.caption}` : ''}
                  </span>
                  {(kf.kind === 'ocr' || kf.ocrStatus) && (
                    <span
                      className={`meeting-badge ${ocrBadge(kf).tone}`}
                      title={kf.ocrError || undefined}
                    >
                      {ocrBadge(kf).label}
                    </span>
                  )}
                </div>
                {kf.imageUrl && (
                  <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 4 }}>
                    {hasVideo && typeof kf.timeSec === 'number' && (
                      <button
                        type="button"
                        className="note-mini-icon-btn"
                        aria-label="ไปยังจังหวะนี้ในวิดีโอ"
                        title="ไปยังจังหวะนี้ในวิดีโอ"
                        onClick={() => seekVideo(kf.timeSec ?? 0)}
                      >
                        <Play size={16} />
                      </button>
                    )}
                    {kf.kind === 'ocr' && kf.id && (kf.ocrStatus !== 'done' || !kf.ocrText) && (
                      <button
                        type="button"
                        className="note-mini-icon-btn"
                        aria-label="อ่านข้อความอีกครั้ง"
                        title="อ่านข้อความอีกครั้ง"
                        onClick={() => {
                          void apiRerunKeyframeOcr(selectedMeeting.id, kf.id || '')
                            .then(setSelectedMeeting)
                            .catch(() => onNotice('อ่านข้อความไม่สำเร็จ'));
                        }}
                      >
                        <RefreshCw size={16} />
                      </button>
                    )}
                    {kf.id && (
                      <button
                        type="button"
                        className="note-mini-icon-btn"
                        aria-label="อ่านละเอียด (Typhoon 2B)"
                        title="อ่านละเอียดด้วย Typhoon OCR 2 (ผ่าน LM Studio)"
                        disabled={detailedOcrId !== null}
                        onClick={() => void handleDetailedOcr(kf)}
                      >
                        {detailedOcrId === kf.id ? (
                          <Loader2 size={16} className="spin-icon" />
                        ) : (
                          <Sparkles size={16} />
                        )}
                      </button>
                    )}
                    <button
                      type="button"
                      className="note-mini-icon-btn"
                      aria-label="คัดลอกรูป"
                      title="คัดลอกรูป"
                      onClick={() => {
                        void copyImageToClipboard(kf.imageUrl || '')
                          .then(() => onNotice('คัดลอกรูปแล้ว วางในแอปอื่นได้เลย'))
                          .catch(() => onNotice('คัดลอกรูปไม่สำเร็จ ลองกดดาวน์โหลดแทน'));
                      }}
                    >
                      <Copy size={16} />
                    </button>
                    <a
                      className="note-mini-icon-btn"
                      href={kf.imageUrl}
                      download={captureFileName(selectedMeeting.title, kf)}
                      aria-label="ดาวน์โหลดรูป"
                      title="ดาวน์โหลดรูป"
                    >
                      <Download size={16} />
                    </a>
                    {kf.id && (
                      <button
                        type="button"
                        className="note-mini-icon-btn"
                        aria-label="ลบรูปนี้"
                        title="ลบรูปนี้"
                        onClick={() => {
                          void apiDeleteMeetingKeyframe(selectedMeeting.id, kf.id || '')
                            .then(setSelectedMeeting)
                            .catch(() => onNotice('ลบรูปไม่สำเร็จ'));
                        }}
                      >
                        <Trash2 size={16} />
                      </button>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        <div className="meetings-detail-split">
          {/* Left Card: Transcript & Speakers */}
          <div className="meetings-card-pane">
            <div className="sticky-board-header">
              <strong>ถอดความ &amp; ผู้พูด ({selectedMeeting.segments?.length || 0} ช่วง)</strong>
              <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                <MeetingTranscribeControl
                  meetingId={selectedMeeting.id}
                  hasVideo={hasVideo}
                  hasTranscript={(selectedMeeting.segments?.length || 0) > 0}
                  refreshKey={asrRefreshKey}
                  onTranscribed={reloadTranscript}
                  onNotice={onNotice}
                />
                {(selectedMeeting.segments?.length || 0) > 0 && (
                  <button
                    type="button"
                    className="v5-btn"
                    disabled={fixingTerms}
                    onClick={() => void handleFixTerms()}
                    title="แทนคำทับศัพท์ตามคำศัพท์จากสไลด์และโปรเจค"
                  >
                    <Wand2 size={13} /> {fixingTerms ? 'กำลังแก้ศัพท์…' : 'แก้ศัพท์'}
                  </button>
                )}
                {projectSlug && (
                  <button
                    type="button"
                    className="v5-btn"
                    onClick={() => {
                      setGlossaryDraft((currentProject?.glossary || []).join('\n'));
                      setGlossaryOpen((o) => !o);
                    }}
                    title="แก้ไขรายการคำศัพท์ของโปรเจคนี้"
                  >
                    <BookOpen size={13} /> คำศัพท์โปรเจค ({currentProject?.glossary?.length || 0})
                  </button>
                )}
                <button
                  type="button"
                  className="v5-btn"
                  onClick={() => setShowHistory((s) => !s)}
                >
                  <History size={13} /> ประวัติแก้ไข ({historySnapshots.length})
                </button>
              </span>
            </div>

            {glossaryOpen && projectSlug && (
              <div className="meetings-history-box" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <strong>คำศัพท์โปรเจค ({currentProject?.name || projectSlug})</strong>
                <span className="muted" style={{ fontSize: 12 }}>
                  ใส่คำศัพท์อังกฤษที่มักพูดในโปรเจคนี้ (บรรทัดละ 1 คำ หรือคั่นด้วยจุลภาค) เช่น Claude, prompt, JSON
                </span>
                <textarea
                  className="sticky-edit-input"
                  rows={3}
                  value={glossaryDraft}
                  onChange={(e) => setGlossaryDraft(e.target.value)}
                  placeholder="Claude&#10;prompt&#10;JSON"
                />
                <div style={{ display: 'flex', gap: 6 }}>
                  <button
                    type="button"
                    className="v5-btn primary"
                    style={{ height: 28, fontSize: 12 }}
                    disabled={savingGlossary}
                    onClick={() => void handleSaveGlossary()}
                  >
                    {savingGlossary ? 'กำลังบันทึก…' : 'บันทึกคำศัพท์'}
                  </button>
                  <button
                    type="button"
                    className="v5-btn"
                    style={{ height: 28, fontSize: 12 }}
                    onClick={() => setGlossaryOpen(false)}
                  >
                    ยกเลิก
                  </button>
                </div>
              </div>
            )}

            {showHistory && (
              <div className="meetings-history-box">
                <strong>Snapshot ใน .history/</strong>
                {historySnapshots.length === 0 ? (
                  <p className="muted" style={{ margin: '4px 0 0', fontSize: 12.5 }}>
                    ยังไม่มีประวัติการแก้ไข (จะสร้างอัตโนมัติเมื่อแก้คำหรือเปลี่ยนชื่อผู้พูด)
                  </p>
                ) : (
                  <ul className="insights-mini-list">
                    {historySnapshots.map((h) => (
                      <li key={h.name} style={{ fontSize: 12.5 }}>
                        <code>{h.name}</code>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            {(selectedMeeting.segments?.length || 0) === 0 ? (
              <p className="muted" style={{ fontSize: 13 }}>
                {hasVideo
                  ? 'ยังไม่มีข้อความถอดความ กด "ถอดเสียง" เพื่อถอดจากวิดีโอที่ลิงก์ไว้'
                  : 'ยังไม่มีข้อความถอดความ ลิงก์วิดีโอประชุมก่อนจึงจะถอดเสียงได้'}
              </p>
            ) : (
              <div className="meetings-transcript-list">
                {selectedMeeting.segments!.map((seg, idx) => {
                  const hasSpeaker = !!(seg.speakerId || seg.speakerName || seg.speaker);
                  const spkId = seg.speakerId || seg.speaker || 'spk_0';
                  const spkLabel = seg.speakerName || seg.speaker || spkId;
                  return (
                    <div key={seg.id || idx} className="transcript-seg-row">
                      <div className="transcript-seg-head">
                        {!hasSpeaker ? null : renameSpeakerId === spkId ? (
                          <span style={{ display: 'inline-flex', gap: 4 }}>
                            <input
                              className="settings-input"
                              style={{ height: 26, padding: '0 8px' }}
                              value={renameSpeakerValue}
                              onChange={(e) => setRenameSpeakerValue(e.target.value)}
                            />
                            <button
                              type="button"
                              className="v5-btn primary"
                              style={{ height: 26, padding: '0 8px', fontSize: 12 }}
                              onClick={() => void handleRenameSpeaker(spkId)}
                            >
                              บันทึก
                            </button>
                            <button
                              type="button"
                              className="v5-btn"
                              style={{ height: 26, padding: '0 8px', fontSize: 12 }}
                              onClick={() => setRenameSpeakerId(null)}
                            >
                              ยกเลิก
                            </button>
                          </span>
                        ) : (
                          <button
                            type="button"
                            className="speaker-pill-btn"
                            title="คลิกเพื่อเปลี่ยนชื่อผู้พูด"
                            onClick={() => {
                              setRenameSpeakerId(spkId);
                              setRenameSpeakerValue(spkLabel);
                            }}
                          >
                            <UserCheck size={12} /> {spkLabel}
                          </button>
                        )}
                        <span className="muted" style={{ fontSize: 11.5 }}>
                          {seg.timestamp || ''}
                        </span>
                        <button
                          type="button"
                          className="note-mini-icon-btn"
                          title="แก้ไขข้อความช่วงนี้"
                          onClick={() => {
                            setEditingSegIdx(idx);
                            setEditingSegText(seg.text);
                          }}
                        >
                          <Edit3 size={12} />
                        </button>
                      </div>

                      {editingSegIdx === idx ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                          <textarea
                            className="sticky-edit-input"
                            value={editingSegText}
                            onChange={(e) => setEditingSegText(e.target.value)}
                          />
                          <div style={{ display: 'flex', gap: 6 }}>
                            <button
                              type="button"
                              className="v5-btn primary"
                              style={{ height: 28, fontSize: 12 }}
                              onClick={() => void handleSaveSegment(idx)}
                            >
                              บันทึกข้อความ
                            </button>
                            <button
                              type="button"
                              className="v5-btn"
                              style={{ height: 28, fontSize: 12 }}
                              onClick={() => setEditingSegIdx(null)}
                            >
                              ยกเลิก
                            </button>
                          </div>
                        </div>
                      ) : (
                        <p className="transcript-seg-text">{seg.text}</p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Resizable Right Panel */}
          {!rightCollapsed && (
            <>
              <div
                className="meetings-resize-handle"
                title="ลากเพื่อปรับความกว้าง (280–620px)"
                onPointerDown={handleResizePointerDown}
              />
              <div className="meetings-card-pane" style={{ width: `${rightWidth}px`, flexShrink: 0 }}>
                <div className="sticky-board-header">
                  <div className="v5-pill-switch">
                    <button
                      type="button"
                      className={rightTab === 'summary' ? 'active' : ''}
                      onClick={() => setRightTab('summary')}
                    >
                      สรุป &amp; งานค้าง
                    </button>
                    {hasSlides && (
                      <button
                        type="button"
                        className={rightTab === 'slides' ? 'active' : ''}
                        onClick={() => setRightTab('slides')}
                      >
                        สไลด์ ({keyframes.length})
                      </button>
                    )}
                    {hasVideo && (
                      <button
                        type="button"
                        className={rightTab === 'speakers' ? 'active' : ''}
                        onClick={() => setRightTab('speakers')}
                      >
                        ผู้พูด
                      </button>
                    )}
                  </div>
                </div>

                {rightTab === 'speakers' && hasVideo ? (
                  <MeetingSpeakersPanel
                    key={`${selectedMeeting.id}-${speakersVersion}`}
                    meetingId={selectedMeeting.id}
                    videoRef={videoRef}
                    voiceprints={voiceprints}
                    onVoiceprintsChange={() => void loadSupporting()}
                    onSpeakersChange={reloadSpeakers}
                    onNotice={onNotice}
                  />
                ) : rightTab === 'summary' || (rightTab === 'speakers' && !hasVideo) ? (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                        <strong style={{ fontSize: 13 }}>สรุปสาระสำคัญ</strong>
                        <button
                          type="button"
                          className="v5-btn"
                          style={{ height: 28, fontSize: 12 }}
                          disabled={summarizing || !hasSummarizableContent}
                          onClick={() => void handleSummarize()}
                          title="สรุปประชุมจากข้อความถอดเสียงและสไลด์"
                        >
                          {summarizing ? (
                            <Loader2 size={13} className="spin-icon" />
                          ) : (
                            <Sparkles size={13} />
                          )}
                          {summarizing ? 'กำลังสรุป…' : 'สรุปประชุม'}
                        </button>
                      </div>
                      <p style={{ margin: '6px 0 0', fontSize: 13.5, lineHeight: 1.55, whiteSpace: 'pre-wrap' }}>
                        {selectedMeeting.summary || 'ยังไม่มีสรุปประชุม'}
                      </p>
                      {selectedMeeting.provenance && (
                        <div className="muted" style={{ marginTop: 6, fontSize: 11.5 }}>
                          {selectedMeeting.provenance.provider}
                          {selectedMeeting.provenance.model
                            ? ` · ${selectedMeeting.provenance.model}`
                            : ''}
                          {selectedMeeting.provenance.generated_at
                            ? ` · ${selectedMeeting.provenance.generated_at}`
                            : ''}
                        </div>
                      )}
                    </div>
                    <div>
                      <strong style={{ fontSize: 13 }}>
                        งานค้าง ({selectedMeeting.actionItems?.length || 0})
                      </strong>
                      {(selectedMeeting.actionItems?.length || 0) === 0 ? (
                        <p className="muted" style={{ margin: '4px 0 0', fontSize: 12.5 }}>
                          ยังไม่มีงานค้าง
                        </p>
                      ) : (
                        <ul className="insights-mini-list">
                          {selectedMeeting.actionItems!.map((a, i) => (
                            <li key={a.id || i}>
                              <label style={{ display: 'flex', alignItems: 'flex-start', gap: 6, cursor: 'pointer' }}>
                                <input
                                  type="checkbox"
                                  checked={Boolean(a.done)}
                                  onChange={() => void handleToggleActionItem(i)}
                                />
                                <span
                                  style={
                                    a.done
                                      ? { textDecoration: 'line-through', opacity: 0.6 }
                                      : undefined
                                  }
                                >
                                  {a.text}
                                  {a.assignee && (
                                    <span className="muted" style={{ fontSize: 11.5 }}>
                                      {' '}
                                      · {a.assignee}
                                    </span>
                                  )}
                                </span>
                              </label>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    <div>
                      <strong style={{ fontSize: 13 }}>
                        ผู้เข้าร่วม ({selectedMeeting.participants?.length || 0})
                      </strong>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                        {(selectedMeeting.participants || []).map((p, i) => (
                          <span key={i} className="rail-count">
                            {p.name || p.email}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {keyframes.map((kf, i) => (
                      <button
                        key={kf.id || i}
                        type="button"
                        className="sticky-picker-item"
                        onClick={() => setLightboxSlide(kf)}
                      >
                        <strong>{kf.caption || `สไลด์ #${i + 1}`}</strong>
                        <span className="muted" style={{ fontSize: 12 }}>
                          {kf.ocrText ? kf.ocrText.slice(0, 80) : kf.timestamp || ''}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>

        {/* Slide Lightbox 16:9 (max-width 920px) */}
        {lightboxSlide && (
          <div className="v5-modal-backdrop" onClick={() => setLightboxSlide(null)}>
            <div
              className="v5-modal slide-lightbox-modal"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="v5-modal-head">
                <h3>{lightboxSlide.caption || 'พรีวิวสไลด์ 16:9'}</h3>
                <button
                  type="button"
                  className="note-mini-icon-btn"
                  onClick={() => setLightboxSlide(null)}
                >
                  <X size={16} />
                </button>
              </div>
              <div className="slide-lightbox-16x9">
                {lightboxSlide.imageUrl ? (
                  <img src={lightboxSlide.imageUrl} alt={lightboxSlide.caption || 'Slide'} />
                ) : (
                  <div className="muted">ไม่มีภาพพรีวิว</div>
                )}
              </div>
              {(lightboxSlide.ocrText || lightboxSlide.id) && (
                <div className="meetings-history-box">
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <strong>ข้อความที่อ่านได้</strong>
                      {lightboxSlide.ocrEngine === 'typhoon' && (
                        <span className="meeting-badge shareable">Typhoon 2B</span>
                      )}
                    </span>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      {lightboxSlide.id && (
                        <button
                          type="button"
                          className="v5-btn"
                          style={{ height: 28, fontSize: 12 }}
                          disabled={detailedOcrId !== null}
                          onClick={() => void handleDetailedOcr(lightboxSlide)}
                          title="อ่านละเอียดด้วย Typhoon OCR 2 (ผ่าน LM Studio)"
                        >
                          {detailedOcrId === lightboxSlide.id ? (
                            <Loader2 size={13} className="spin-icon" />
                          ) : (
                            <Sparkles size={13} />
                          )}
                          {detailedOcrId === lightboxSlide.id ? 'กำลังอ่านละเอียด…' : 'อ่านละเอียด'}
                        </button>
                      )}
                      {lightboxSlide.ocrText && (
                        <button
                          type="button"
                          className="note-mini-icon-btn"
                          aria-label="คัดลอกข้อความ"
                          title="คัดลอกข้อความ"
                          onClick={() => {
                            void navigator.clipboard
                              .writeText(lightboxSlide.ocrText || '')
                              .then(() => onNotice('คัดลอกข้อความแล้ว'))
                              .catch(() => onNotice('คัดลอกข้อความไม่สำเร็จ'));
                          }}
                        >
                          <Copy size={16} />
                        </button>
                      )}
                    </span>
                  </div>
                  {lightboxSlide.ocrText ? (
                    <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{lightboxSlide.ocrText}</div>
                  ) : (
                    <div className="muted" style={{ fontSize: 12.5 }}>
                      ยังไม่มีข้อความที่อ่านได้ — กด &quot;อ่านละเอียด&quot; เพื่ออ่านด้วย Typhoon OCR 2
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    );
  }

  // ---------- Level 1: Folder Hub ----------
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="v5-scroll-page" data-testid="meetings-hub-view">
      <div className="meetings-container">
        <div className="meetings-hub-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 18 }}>บันทึกประชุม (Meetings)</h2>
            <span className="muted" style={{ fontSize: 13 }}>
              เริ่มต้นเป็น <code>local_only</code> เสมอ · รองรับรายการ 200+ ด้วย Pagination
            </span>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="v5-btn"
              disabled={scanningWatch}
              onClick={() => void handleScanWatchFolder()}
              title="สแกนไฟล์อัดใหม่ในโฟลเดอร์อัดเข้ากล่องรับ (inbox)"
            >
              <RefreshCw size={14} /> {scanningWatch ? 'กำลังสแกน…' : 'สแกนโฟลเดอร์อัด'}
            </button>
            <button type="button" className="v5-btn" onClick={() => setVoiceModalOpen(true)}>
              <Mic size={14} /> คลังเสียง ({voiceprints.length})
            </button>
            <button type="button" className="v5-btn primary" onClick={() => setCreateOpen(true)}>
              <Plus size={14} /> + เพิ่มประชุม
            </button>
          </div>
        </div>

        {/* Summary Stats */}
        <div className="insights-stats-grid">
          <div className="insights-stat-card">
            <span className="insights-stat-icon teal">
              <Video size={16} />
            </span>
            <div className="insights-stat-meta">
              <strong>{total}</strong>
              <span>ประชุมทั้งหมด</span>
            </div>
          </div>
          <div className="insights-stat-card">
            <span className="insights-stat-icon rose">
              <Clock size={16} />
            </span>
            <div className="insights-stat-meta">
              <strong>{openActionCount}</strong>
              <span>งานค้าง (หน้านี้)</span>
            </div>
          </div>
          <div className="insights-stat-card">
            <span className="insights-stat-icon indigo">
              <Users size={16} />
            </span>
            <div className="insights-stat-meta">
              <strong>{voiceprints.length}</strong>
              <span>เสียงผู้พูดที่จำได้</span>
            </div>
          </div>
        </div>

        {/* Plan 2.5 Slots: inbox/ & broken/ */}
        {inboxItems.length > 0 && (
          <div className="meetings-inbox-confirm-bar">
            <div>
              <strong>อัดใหม่ {inboxItems.length} รายการ — รอยืนยัน</strong>
              <div className="muted" style={{ fontSize: 12.5 }}>
                พบไฟล์ใน <code>general/meetings/inbox/</code> (ยังไม่รวมในยอดประชุมหรือ source_hash)
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {inboxItems.slice(0, 5).map((item) => (
                <div key={item.id} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                  <button
                    type="button"
                    className="v5-btn primary"
                    onClick={() => void openMeetingDetail(item)}
                  >
                    ตรวจหลักฐาน: {item.title || item.id}
                  </button>
                  <button
                    type="button"
                    className="v5-btn danger"
                    disabled={dismissingId === item.id}
                    title="ไฟล์นี้ไม่เกี่ยวข้อง — ซ่อนถาวรและไม่สแกนซ้ำ"
                    onClick={() => void handleDismissInbox(item)}
                  >
                    <X size={13} /> ไม่เกี่ยวข้อง
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {brokenItems.length > 0 && (
          <div className="meetings-error-card" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <AlertTriangle size={16} />
              <div>
                <strong>พบไฟล์อัดไม่สมบูรณ์ {brokenItems.length} รายการใน broken/</strong>
                <div className="muted" style={{ fontSize: 12.5 }}>
                  {brokenItems.map((b) => b.title || b.id).join(', ')}
                </div>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {brokenItems.slice(0, 5).map((b) => (
                <button
                  key={b.id}
                  type="button"
                  className="v5-btn danger"
                  disabled={dismissingId === b.id}
                  title={`ลบรายการเสีย "${b.title || b.id}" และไม่แสดงซ้ำ`}
                  onClick={() => void handleDismissInbox(b)}
                >
                  <X size={13} /> ซ่อน: {b.title || b.id}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Filter & Controlled Search */}
        <div className="meetings-filter-bar">
          <div className="v5-pill-switch">
            <button
              type="button"
              className={filterMode === 'all' ? 'active' : ''}
              onClick={() => setFilterMode('all')}
            >
              ทั้งหมด
            </button>
            <button
              type="button"
              className={filterMode === 'local_only' ? 'active' : ''}
              onClick={() => setFilterMode('local_only')}
            >
              เฉพาะในเครื่อง
            </button>
            <button
              type="button"
              className={filterMode === 'shareable' ? 'active' : ''}
              onClick={() => setFilterMode('shareable')}
            >
              แชร์ได้
            </button>
            <button
              type="button"
              className={filterMode === 'has_tasks' ? 'active' : ''}
              onClick={() => setFilterMode('has_tasks')}
            >
              มีงานค้าง
            </button>
          </div>

          <div className="notes-search-box" style={{ minWidth: 240 }}>
            <Search size={14} />
            <input
              aria-label="ค้นหาประชุม"
              placeholder="ค้นหาชื่อเรื่อง สรุป หรือวันที่…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>
        </div>

        {/* List or Real Empty State */}
        {loading ? (
          <p className="muted" style={{ fontSize: 13 }}>กำลังโหลดรายการประชุม…</p>
        ) : filteredMeetings.length === 0 ? (
          <div className="insights-card meetings-empty-state">
            <Video size={28} style={{ color: 'var(--ink-3)' }} />
            <h3 style={{ margin: '8px 0 4px' }}>ยังไม่มีบันทึกประชุมในขอบเขตนี้</h3>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>
              กด <strong>+ เพิ่มประชุม</strong> เพื่อสร้างบันทึกวันเวลาและผู้เข้าร่วมจากดิสก์จริง (ไม่พึ่ง Google OAuth)
            </p>
          </div>
        ) : (
          <div className="meetings-list-stack">
            {filteredMeetings.map((m) => (
              <button
                key={m.id}
                type="button"
                className="meeting-row-card"
                onClick={() => void openMeetingDetail(m)}
              >
                <div className="meeting-row-main">
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <strong>{m.title}</strong>
                    <span className={`meeting-badge ${m.visibility === 'shareable' ? 'shareable' : 'local'}`}>
                      {m.visibility === 'local_only' ? 'local_only' : 'shareable'}
                    </span>
                    <span className="rail-count">{m.scope}</span>
                  </div>
                  <div className="muted" style={{ fontSize: 12.5 }}>
                    <Calendar size={12} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                    {m.date} {m.startTime}
                    {m.summary ? ` · ${m.summary.slice(0, 90)}` : ''}
                  </div>
                </div>
                <span className="muted" style={{ fontSize: 12 }}>
                  {(m.participants || []).length} คน
                </span>
              </button>
            ))}
          </div>
        )}

        {/* Pagination */}
        {total > PAGE_SIZE && (
          <div className="meetings-pagination">
            <button
              type="button"
              className="v5-btn"
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
            >
              <ChevronLeft size={14} /> ก่อนหน้า
            </button>
            <span className="muted" style={{ fontSize: 12.5 }}>
              หน้า {page + 1} / {totalPages} (ทั้งหมด {total} รายการ)
            </span>
            <button
              type="button"
              className="v5-btn"
              disabled={(page + 1) * PAGE_SIZE >= total}
              onClick={() => setPage((p) => p + 1)}
            >
              ถัดไป <ChevronRight size={14} />
            </button>
          </div>
        )}
      </div>

      {/* Create Meeting Modal (Date/Time first, title optional, offline contacts) */}
      {createOpen && (
        <div className="v5-modal-backdrop" onClick={() => setCreateOpen(false)}>
          <form
            className="v5-modal"
            onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => void handleCreateMeeting(e)}
          >
            <div className="v5-modal-head">
              <h3>เพิ่มบันทึกประชุมใหม่</h3>
              <button
                type="button"
                className="note-mini-icon-btn"
                onClick={() => setCreateOpen(false)}
              >
                <X size={16} />
              </button>
            </div>

            <div className="meetings-form-row">
              <div className="v5-field" style={{ flex: 1 }}>
                <label>วันที่ประชุม</label>
                <input
                  type="date"
                  className="settings-input"
                  value={newDate}
                  onChange={(e) => setNewDate(e.target.value)}
                  required
                />
              </div>
              <div className="v5-field" style={{ width: 110 }}>
                <label>เวลาเริ่ม</label>
                <input
                  type="time"
                  className="settings-input"
                  value={newStartTime}
                  onChange={(e) => setNewStartTime(e.target.value)}
                  required
                />
              </div>
              <div className="v5-field" style={{ width: 110 }}>
                <label>เวลาจบ</label>
                <input
                  type="time"
                  className="settings-input"
                  value={newEndTime}
                  onChange={(e) => setNewEndTime(e.target.value)}
                />
              </div>
            </div>

            <div className="v5-field">
              <label>หัวข้อประชุม (ไม่บังคับ — เว้นว่างจะตั้งจากวันเวลาให้อัตโนมัติ)</label>
              <input
                className="settings-input"
                placeholder="เช่น Daily Sync, คุยงานลูกค้า…"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
              />
            </div>

            <div className="v5-field">
              <label>ผู้เข้าร่วม (เลือกจาก shared/contacts.json หรือพิมพ์/วางรายชื่อเอง)</label>
              {contacts.length > 0 && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 6 }}>
                  {contacts.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      className="v5-btn"
                      style={{ height: 26, fontSize: 12, padding: '0 10px' }}
                      onClick={() =>
                        setSelectedParticipants((prev) => [
                          ...prev,
                          { name: c.name || c.email, nickname: c.nickname, email: c.email }
                        ])
                      }
                    >
                      + {c.name || c.email}
                    </button>
                  ))}
                </div>
              )}
              <div style={{ display: 'flex', gap: 6 }}>
                <input
                  className="settings-input"
                  style={{ flex: 1 }}
                  placeholder="พิมพ์ชื่อหรืออีเมลคั่นด้วย , หรือวางหลายชื่อ…"
                  value={manualParticipantInput}
                  onChange={(e) => setManualParticipantInput(e.target.value)}
                />
                <button
                  type="button"
                  className="v5-btn"
                  onClick={handleAddManualParticipants}
                >
                  <UserPlus size={13} /> เพิ่ม
                </button>
              </div>
              {selectedParticipants.length > 0 && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                  {selectedParticipants.map((p, idx) => (
                    <span key={idx} className="sticky-link-chip">
                      <span>{p.name || p.email}</span>
                      <button
                        type="button"
                        className="sticky-link-del"
                        onClick={() =>
                          setSelectedParticipants((prev) => prev.filter((_, i) => i !== idx))
                        }
                      >
                        <X size={10} />
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="v5-field">
              <label>ความเป็นส่วนตัว</label>
              <div className="v5-pill-switch" style={{ alignSelf: 'flex-start' }}>
                <button
                  type="button"
                  className={newVisibility === 'local_only' ? 'active' : ''}
                  onClick={() => setNewVisibility('local_only')}
                >
                  เฉพาะในเครื่อง (local_only)
                </button>
                <button
                  type="button"
                  className={newVisibility === 'shareable' ? 'active' : ''}
                  onClick={() => setNewVisibility('shareable')}
                >
                  แชร์ให้ AI Cloud ได้ (shareable)
                </button>
              </div>
            </div>

            <div className="v5-modal-actions">
              <button type="button" className="v5-btn" onClick={() => setCreateOpen(false)}>
                ยกเลิก
              </button>
              <button type="submit" className="v5-btn primary">
                สร้างบันทึกประชุม
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Voiceprint Directory Modal */}
      {voiceModalOpen && (
        <div className="v5-modal-backdrop" onClick={() => setVoiceModalOpen(false)}>
          <div className="v5-modal" onClick={(e) => e.stopPropagation()}>
            <div className="v5-modal-head">
              <h3>คลังเสียงผู้พูด (Voiceprints — Embedding เท่านั้น)</h3>
              <button
                type="button"
                className="note-mini-icon-btn"
                onClick={() => setVoiceModalOpen(false)}
              >
                <X size={16} />
              </button>
            </div>

            <form
              style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}
              onSubmit={(e) => {
                e.preventDefault();
                if (!vpName.trim()) return;
                void apiCreateVoiceprint({
                  name: vpName.trim(),
                  nickname: vpNick.trim(),
                  embedding: []
                }).then((created) => {
                  setVoiceprints((prev) => [...prev, created]);
                  setVpName('');
                  setVpNick('');
                  onNotice(`เพิ่มเสียง ${created.name} แล้ว`);
                });
              }}
            >
              <input
                className="settings-input"
                style={{ flex: 1 }}
                placeholder="ชื่อผู้พูด…"
                value={vpName}
                onChange={(e) => setVpName(e.target.value)}
              />
              <input
                className="settings-input"
                style={{ width: 110 }}
                placeholder="ชื่อเล่น…"
                value={vpNick}
                onChange={(e) => setVpNick(e.target.value)}
              />
              <button type="submit" className="v5-btn primary">
                เพิ่ม
              </button>
            </form>

            {voiceprints.length === 0 ? (
              <p className="muted" style={{ fontSize: 13 }}>
                ยังไม่มีคลังเสียงใน <code>shared/voiceprints/</code>
              </p>
            ) : (
              <div className="sticky-link-picker-list">
                {voiceprints.map((vp) => (
                  <div key={vp.id} className="sticky-picker-item">
                    <div>
                      <strong>{vp.name}</strong>
                      {vp.nickname ? ` (${vp.nickname})` : ''}
                    </div>
                    <button
                      type="button"
                      className="v5-btn danger"
                      style={{ height: 28, fontSize: 12 }}
                      onClick={() => {
                        void apiDeleteVoiceprint(vp.id).then(() => {
                          setVoiceprints((prev) => prev.filter((x) => x.id !== vp.id));
                          onNotice(`ลบเสียง ${vp.name} (Forget Speaker) แล้ว`);
                        });
                      }}
                    >
                      Forget Speaker
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
