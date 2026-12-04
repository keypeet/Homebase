import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Circle,
  Code2,
  ExternalLink,
  FileText,
  Globe,
  Image as ImageIcon,
  Paperclip,
  Pin,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  Upload,
  Youtube
} from 'lucide-react';
import {
  apiCaptureKnowledge,
  apiDeleteKnowledge,
  apiFetchKnowledgeContent,
  apiGenerateKnowledgeDigest,
  apiGetBoard,
  apiListKnowledge,
  apiListKnowledgeDigests,
  apiMoveItem,
  apiSaveBoard,
  apiSummarizeKnowledge,
  apiUpdateKnowledge,
  apiUploadKnowledge,
  type KnowledgeDigest,
  type KnowledgeItem
} from '../lib/api';
import { useNotesStore } from '../store/notesStore';

interface KnowledgeViewProps {
  onNotice: (msg: string) => void;
}

const REASON_CHIPS = ['ใช้อ้างอิง', 'ไอเดียต่อยอด', 'ต้องลองทำ', 'เก็บไว้อ่าน'];

function SourceCircle({ sourceType }: { sourceType?: string }) {
  const kind = (sourceType || 'web').toLowerCase();
  const labelMap: Record<string, string> = {
    youtube: 'YouTube',
    github: 'GitHub',
    pdf: 'PDF',
    image: 'รูปภาพ',
    note: 'ข้อความ',
    web: 'Web'
  };
  const label = labelMap[kind] || 'Web';
  return (
    <span className={`k-type-circle is-${kind}`} title={label} aria-label={label}>
      {kind === 'youtube' ? (
        <Youtube size={14} />
      ) : kind === 'github' ? (
        <Code2 size={14} />
      ) : kind === 'pdf' ? (
        <FileText size={14} />
      ) : kind === 'image' ? (
        <ImageIcon size={14} />
      ) : kind === 'note' ? (
        <Paperclip size={14} />
      ) : (
        <Globe size={14} />
      )}
    </span>
  );
}

export function KnowledgeView({ onNotice }: KnowledgeViewProps) {
  const { activeScope, projects } = useNotesStore();

  const [items, setItems] = useState<KnowledgeItem[]>([]);
  const [digests, setDigests] = useState<Record<string, KnowledgeDigest>>({});
  const [loading, setLoading] = useState(true);
  const [filterRead, setFilterRead] = useState<'all' | 'unread' | 'read'>('all');
  const [searchQuery, setSearchQuery] = useState('');

  // Quick Capture form
  const [captureOpen, setCaptureOpen] = useState(true);
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [reason, setReason] = useState(REASON_CHIPS[0]);
  const [clipText, setClipText] = useState('');
  const [showClipBox, setShowClipBox] = useState(false);
  const [fetchUrl, setFetchUrl] = useState(true);
  const [autoSummarize, setAutoSummarize] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [targetScope, setTargetScope] = useState<string>(
    activeScope === 'all' ? 'general' : activeScope
  );
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Per-item & per-day interactive states
  const [summarizingIds, setSummarizingIds] = useState<Record<string, boolean>>({});
  const [fetchingIds, setFetchingIds] = useState<Record<string, boolean>>({});
  const [digestBusyDays, setDigestBusyDays] = useState<Record<string, boolean>>({});
  const [expandedDigests, setExpandedDigests] = useState<Record<string, boolean>>({});
  const [expandedContents, setExpandedContents] = useState<Record<string, boolean>>({});
  const [pinnedIds, setPinnedIds] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setTargetScope(activeScope === 'all' ? 'general' : activeScope);
  }, [activeScope]);

  const loadKnowledge = useCallback(async () => {
    setLoading(true);
    try {
      const readParam =
        filterRead === 'all' ? undefined : filterRead === 'read';
      const [itemsRes, digestsRes] = await Promise.all([
        apiListKnowledge(activeScope, { read: readParam }),
        apiListKnowledgeDigests().catch(() => ({ digests: [] }))
      ]);
      setItems(itemsRes.items || []);
      const digestMap: Record<string, KnowledgeDigest> = {};
      for (const d of digestsRes?.digests || []) {
        if (d?.date) digestMap[d.date] = d;
      }
      setDigests(digestMap);
    } catch {
      setItems([]);
      setDigests({});
    } finally {
      setLoading(false);
    }
  }, [activeScope, filterRead]);

  useEffect(() => {
    void loadKnowledge();
  }, [loadKnowledge]);

  const handleCapture = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!url.trim() && !title.trim() && !clipText.trim()) return;
    setCapturing(true);
    try {
      const created = await apiCaptureKnowledge({
        scope: targetScope,
        url: url.trim(),
        title: title.trim(),
        reason: reason.trim(),
        content: clipText.trim(),
        fetchUrl,
        summarize: autoSummarize
      });
      setUrl('');
      setTitle('');
      setClipText('');
      if (created.summarizeError) {
        onNotice(`บันทึก "${created.title}" แล้ว (ย่อย AI ยังไม่พร้อม: ${created.summarizeError})`);
      } else if (
        created.fetchStatus === 'failed' ||
        created.fetchStatus === 'partial' ||
        created.fetchStatus === 'empty'
      ) {
        onNotice(
          `บันทึก "${created.title}" แล้ว (${created.fetchError || 'ดึงเนื้อหาได้ไม่ครบ'})`
        );
      } else {
        onNotice(`บันทึก "${created.title}" ลงคลังความรู้แล้ว`);
      }
      await loadKnowledge();
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'บันทึกลิงก์ไม่สำเร็จ');
    } finally {
      setCapturing(false);
    }
  };

  const handleFileUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    try {
      const created = await apiUploadKnowledge(file, {
        scope: targetScope,
        title: title.trim(),
        reason: reason.trim(),
        summarize: autoSummarize
      });
      setTitle('');
      if (created.summarizeError) {
        onNotice(`อัปโหลด "${created.title}" แล้ว (ย่อย AI ยังไม่พร้อม: ${created.summarizeError})`);
      } else if (
        created.fetchStatus === 'failed' ||
        created.fetchStatus === 'partial' ||
        created.fetchStatus === 'empty'
      ) {
        onNotice(
          `อัปโหลด "${created.title}" แล้ว (${created.fetchError || 'อ่านเนื้อหาจากไฟล์ไม่ได้'})`
        );
      } else {
        onNotice(`อัปโหลด "${created.title}" ลงคลังความรู้แล้ว`);
      }
      await loadKnowledge();
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'อัปโหลดไฟล์ไม่สำเร็จ');
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleSummarizeItem = async (item: KnowledgeItem) => {
    setSummarizingIds((prev) => ({ ...prev, [item.id]: true }));
    try {
      const updated = await apiSummarizeKnowledge(item.id);
      setItems((prev) => prev.map((x) => (x.id === item.id ? updated : x)));
      onNotice(`ย่อยความรู้ "${updated.title}" เรียบร้อยแล้ว`);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'ย่อยความรู้ไม่สำเร็จ');
    } finally {
      setSummarizingIds((prev) => ({ ...prev, [item.id]: false }));
    }
  };

  const handleRefetchItem = async (item: KnowledgeItem) => {
    setFetchingIds((prev) => ({ ...prev, [item.id]: true }));
    try {
      const updated = await apiFetchKnowledgeContent(item.id);
      setItems((prev) => prev.map((x) => (x.id === item.id ? updated : x)));
      onNotice(
        updated.fetchStatus === 'failed'
          ? `ดึงเนื้อหาไม่สำเร็จ: ${updated.fetchError || 'ลองใหม่อีกครั้ง'}`
          : `ดึงเนื้อหา "${updated.title}" สำเร็จ`
      );
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'ดึงเนื้อหาไม่สำเร็จ');
    } finally {
      setFetchingIds((prev) => ({ ...prev, [item.id]: false }));
    }
  };

  const handleGenerateDigest = async (day: string) => {
    setDigestBusyDays((prev) => ({ ...prev, [day]: true }));
    try {
      const digest = await apiGenerateKnowledgeDigest(day, { scope: activeScope });
      setDigests((prev) => ({ ...prev, [day]: digest }));
      setExpandedDigests((prev) => ({ ...prev, [day]: true }));
      onNotice(`สร้างสรุปรายวัน ${day} เรียบร้อยแล้ว`);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'สร้างสรุปรายวันไม่สำเร็จ');
    } finally {
      setDigestBusyDays((prev) => ({ ...prev, [day]: false }));
    }
  };

  const handlePinToBoard = async (item: KnowledgeItem) => {
    const boardScope = item.scope === 'all' ? 'general' : item.scope || 'general';
    try {
      const board = await apiGetBoard(boardScope);
      const firstCol = board.columns?.[0]?.id || 'todo';
      const nextCard = {
        id: `card-${Date.now().toString(36)}`,
        columnId: firstCol,
        text: item.whatIsIt ? `${item.title}\n${item.whatIsIt}` : item.title,
        color: '#dbeafe',
        x: 24 + ((board.cards.length * 28) % 180),
        y: 24 + ((board.cards.length * 28) % 180),
        links: [
          {
            id: `lnk-${Date.now().toString(36)}`,
            kind: 'knowledge' as const,
            label: item.title,
            target: item.id,
            date: item.date
          }
        ],
        createdAt: Date.now(),
        updatedAt: Date.now(),
        isNew: true
      };
      await apiSaveBoard(boardScope, {
        ...board,
        cards: [...board.cards, nextCard]
      });
      setPinnedIds((prev) => ({ ...prev, [item.id]: true }));
      onNotice(`แปะ "${item.title}" ขึ้นกระดานแล้ว`);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : 'แปะขึ้นกระดานไม่สำเร็จ');
    }
  };

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return items.filter(
      (k) =>
        !q ||
        k.title.toLowerCase().includes(q) ||
        k.url.toLowerCase().includes(q) ||
        k.reason.toLowerCase().includes(q) ||
        k.summary.toLowerCase().includes(q) ||
        (k.whatIsIt || '').toLowerCase().includes(q) ||
        (k.tags || []).some((t) => t.toLowerCase().includes(q))
    );
  }, [items, searchQuery]);

  const groupedByDate = useMemo(() => {
    const groups = new Map<string, KnowledgeItem[]>();
    for (const item of filteredItems) {
      const d = item.date || new Date(item.createdAt || Date.now()).toISOString().slice(0, 10);
      const list = groups.get(d) || [];
      list.push(item);
      groups.set(d, list);
    }
    return Array.from(groups.entries()).sort((a, b) => b[0].localeCompare(a[0]));
  }, [filteredItems]);

  const canSubmit = Boolean(url.trim() || title.trim() || clipText.trim()) && !capturing;

  return (
    <div className="v5-scroll-page" data-testid="knowledge-view">
      <div className="knowledge-container">
        {/* Clean Quick Capture Card (full width matching cards below, collapsible) */}
        <form
          className={`knowledge-capture-card${captureOpen ? '' : ' is-collapsed'}`}
          onSubmit={(e) => void handleCapture(e)}
        >
          <div className="sticky-board-header">
            <div>
              <h2 style={{ margin: 0, fontSize: 17 }}>ความรู้</h2>
              <span className="muted" style={{ fontSize: 12.5 }}>
                เก็บลิงก์ YouTube บทความ ไฟล์ หรือข้อความสั้น ๆ แล้วให้ AI ในเครื่องย่อยให้เข้าใจง่าย
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              {captureOpen && (
                <>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".md,.txt,.png,.jpg,.jpeg,.webp,.pdf"
                    style={{ display: 'none' }}
                    onChange={(e) => void handleFileUpload(e.target.files?.[0])}
                  />
                  <button
                    type="button"
                    className="v5-btn"
                    disabled={uploading}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Upload size={13} /> {uploading ? 'กำลังอัปโหลด…' : 'อัปโหลดไฟล์'}
                  </button>
                  <button
                    type="button"
                    className="v5-btn"
                    onClick={() => setShowClipBox((v) => !v)}
                  >
                    <Paperclip size={13} /> {showClipBox ? 'ซ่อน Quick Clip' : 'แนบข้อความ'}
                  </button>
                </>
              )}
              <button
                type="button"
                className="v5-btn"
                aria-expanded={captureOpen}
                onClick={() => setCaptureOpen((v) => !v)}
              >
                {captureOpen ? (
                  <>
                    <ChevronUp size={13} /> พับเก็บ
                  </>
                ) : (
                  <>
                    <ChevronDown size={13} /> เปิดฟอร์มเก็บความรู้
                  </>
                )}
              </button>
            </div>
          </div>

          {captureOpen && (
            <>
              <div className="knowledge-capture-row">
                <input
                  className="settings-input"
                  style={{ flex: 2 }}
                  placeholder="วางลิงก์ (URL / YouTube / GitHub / บทความ)…"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
                <input
                  className="settings-input"
                  style={{ flex: 1.3 }}
                  placeholder="ชื่อเรื่อง (ไม่บังคับ — ดึงจากเว็บได้)…"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
                <select
                  className="settings-select"
                  aria-label="เลือกโปรเจคปลายทาง"
                  value={targetScope}
                  onChange={(e) => setTargetScope(e.target.value)}
                >
                  <option value="general">ทั่วไป (General)</option>
                  {projects
                    .filter((p) => !p.hidden)
                    .map((p) => (
                      <option key={p.slug} value={`project:${p.slug}`}>
                        {p.name}
                      </option>
                    ))}
                </select>
              </div>

              {showClipBox && (
                <textarea
                  className="settings-input k-clip-textarea"
                  rows={3}
                  placeholder="แปะข้อความที่คัดลอกมาหรือโน้ตสั้น ๆ (Quick Clip)…"
                  value={clipText}
                  onChange={(e) => setClipText(e.target.value)}
                />
              )}

              <div className="knowledge-reason-row">
                <span className="muted" style={{ fontSize: 12.5 }}>เหตุผลที่เซฟ:</span>
                {REASON_CHIPS.map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    className={`knowledge-reason-chip ${reason === chip ? 'active' : ''}`}
                    onClick={() => setReason(chip)}
                  >
                    {chip}
                  </button>
                ))}

                <div className="k-capture-extras">
                  <label className="k-checkbox-label">
                    <input
                      type="checkbox"
                      checked={fetchUrl}
                      onChange={(e) => setFetchUrl(e.target.checked)}
                    />
                    ดึงเนื้อหาจากลิงก์
                  </label>
                  <label className="k-checkbox-label">
                    <input
                      type="checkbox"
                      checked={autoSummarize}
                      onChange={(e) => setAutoSummarize(e.target.checked)}
                    />
                    ย่อยด้วย AI ทันที
                  </label>
                </div>

                <button type="submit" className="v5-btn primary" disabled={!canSubmit}>
                  <Plus size={14} /> {capturing ? 'กำลังบันทึก…' : 'เก็บความรู้'}
                </button>
              </div>
            </>
          )}
        </form>

        {/* Filter & Search Bar */}
        <div className="meetings-filter-bar">
          <div className="v5-pill-switch">
            <button
              type="button"
              className={filterRead === 'all' ? 'active' : ''}
              onClick={() => setFilterRead('all')}
            >
              เรียงตามวัน
            </button>
            <button
              type="button"
              className={filterRead === 'unread' ? 'active' : ''}
              onClick={() => setFilterRead('unread')}
            >
              ยังไม่ได้อ่าน
            </button>
            <button
              type="button"
              className={filterRead === 'read' ? 'active' : ''}
              onClick={() => setFilterRead('read')}
            >
              อ่านแล้ว
            </button>
          </div>

          <div className="notes-search-box" style={{ minWidth: 240 }}>
            <Search size={14} />
            <input
              aria-label="ค้นหาความรู้"
              placeholder="ค้นหาชื่อเรื่อง แท็ก เหตุผล หรือ URL…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>
        </div>

        {/* Day-Badge Grouped List or Real Empty State */}
        {loading ? (
          <p className="muted" style={{ fontSize: 13 }}>กำลังโหลดคลังความรู้…</p>
        ) : groupedByDate.length === 0 ? (
          <div className="insights-card meetings-empty-state">
            <BookOpen size={28} style={{ color: 'var(--ink-3)' }} />
            <h3 style={{ margin: '8px 0 4px' }}>ยังไม่มีความรู้ที่บันทึกไว้</h3>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>
              วางลิงก์ อัปโหลดไฟล์ หรือแปะข้อความด้านบนเพื่อเริ่มสะสมคลังความรู้รายวัน
            </p>
          </div>
        ) : (
          <div className="knowledge-days-stack">
            {groupedByDate.map(([day, dayItems]) => {
              const unreadCount = dayItems.filter((i) => !i.read).length;
              const topReasons = Array.from(
                new Set(dayItems.map((i) => i.reason).filter(Boolean))
              ).slice(0, 3);
              const digest = digests[day];
              const digestBusy = Boolean(digestBusyDays[day]);
              const digestExpanded = Boolean(expandedDigests[day]);
              return (
                <section key={day} className="knowledge-day-group">
                  <div className="knowledge-day-header">
                    <span className="k-day-badge">{day}</span>
                    <span className="muted" style={{ fontSize: 12.5 }}>
                      {dayItems.length} รายการ · ยังไม่อ่าน {unreadCount}
                    </span>
                    <button
                      type="button"
                      className="v5-btn k-digest-btn"
                      disabled={digestBusy}
                      onClick={() => void handleGenerateDigest(day)}
                    >
                      <Sparkles size={13} /> {digestBusy ? 'กำลังสรุป…' : 'สรุปรายวัน'}
                    </button>
                  </div>

                  {/* Daily Interest Summary Box */}
                  <div className="knowledge-day-summary-card">
                    <div className="knowledge-day-summary">
                      <Sparkles size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                      <span style={{ flex: 1 }}>
                        {digest ? (
                          <>
                            <strong>วันนี้สนใจเรื่องอะไรบ้าง:</strong> {digest.interestHeadline}
                          </>
                        ) : (
                          <>
                            วันนี้สนใจเรื่องอะไรบ้าง: เก็บ {dayItems.length} เรื่อง
                            {topReasons.length > 0 ? ` · แนวโน้ม: ${topReasons.join(', ')}` : ''}
                          </>
                        )}
                      </span>
                      {digest && (
                        <button
                          type="button"
                          className="note-mini-icon-btn"
                          title={digestExpanded ? 'ย่อสรุปรายวัน' : 'ดูสรุปรายวัน'}
                          onClick={() =>
                            setExpandedDigests((prev) => ({ ...prev, [day]: !prev[day] }))
                          }
                        >
                          {digestExpanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                        </button>
                      )}
                    </div>

                    {digest && digest.interestSignals?.length > 0 && (
                      <div className="k-tags-row" style={{ marginTop: 6 }}>
                        {digest.interestSignals.map((sig) => (
                          <span key={sig} className="k-signal-pill">
                            {sig}
                          </span>
                        ))}
                      </div>
                    )}

                    {digest && digestExpanded && (
                      <pre className="k-digest-body">
                        {digest.digestBody || digest.digestMarkdown}
                      </pre>
                    )}
                  </div>

                  <div className="knowledge-items-grid">
                    {dayItems.map((item) => {
                      const has3Box = Boolean(
                        item.whatIsIt || (item.keyPoints && item.keyPoints.length > 0) || item.howToApply
                      );
                      const isSummarizing = Boolean(summarizingIds[item.id]);
                      const isFetching = Boolean(fetchingIds[item.id]);
                      const showContent = Boolean(expandedContents[item.id]);
                      const isPinned = Boolean(pinnedIds[item.id]);
                      const suggestedSlug = item.suggestedProject || '';
                      const showSuggest =
                        suggestedSlug &&
                        item.scope !== `project:${suggestedSlug}` &&
                        projects.some((p) => p.slug === suggestedSlug);

                      return (
                        <article
                          key={item.id}
                          className={`knowledge-item-card ${item.read ? 'is-read' : ''}`}
                        >
                          <div className="knowledge-item-top">
                            <SourceCircle sourceType={item.sourceType} />

                            <button
                              type="button"
                              className="note-mini-icon-btn"
                              title={item.read ? 'ทำเครื่องหมายยังไม่อ่าน' : 'ทำเครื่องหมายอ่านแล้ว'}
                              onClick={() => {
                                void apiUpdateKnowledge(item.id, { read: !item.read }).then(() => {
                                  setItems((prev) =>
                                    prev.map((x) =>
                                      x.id === item.id ? { ...x, read: !item.read } : x
                                    )
                                  );
                                });
                              }}
                            >
                              {item.read ? (
                                <CheckCircle2 size={16} style={{ color: 'var(--ok)' }} />
                              ) : (
                                <Circle size={16} />
                              )}
                            </button>

                            <div style={{ flex: 1, minWidth: 0 }}>
                              <strong className="knowledge-item-title">{item.title}</strong>
                              {item.url && (
                                <a
                                  href={item.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="knowledge-item-url"
                                >
                                  <ExternalLink size={11} /> {item.url}
                                </a>
                              )}
                              {item.assetPath && !item.url && (
                                <a
                                  href={`/api/knowledge/${encodeURIComponent(item.id)}/asset`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="knowledge-item-url"
                                >
                                  <Paperclip size={11} /> {item.assetPath}
                                </a>
                              )}
                            </div>

                            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                              <select
                                className="settings-select"
                                style={{ height: 26, fontSize: 11.5 }}
                                value={item.scope}
                                title="ย้ายไปโปรเจคอื่น"
                                onChange={(e) => {
                                  const nextScope = e.target.value;
                                  void apiMoveItem('knowledge', item.id, nextScope).then(() => {
                                    onNotice('ย้ายรายการความรู้แล้ว');
                                    void loadKnowledge();
                                  });
                                }}
                              >
                                <option value="general">ทั่วไป</option>
                                {projects.map((p) => (
                                  <option key={p.slug} value={`project:${p.slug}`}>
                                    {p.name}
                                  </option>
                                ))}
                              </select>

                              <button
                                type="button"
                                className="note-mini-icon-btn"
                                title="ลบ"
                                onClick={() => {
                                  void apiDeleteKnowledge(item.id).then(() => {
                                    setItems((prev) => prev.filter((x) => x.id !== item.id));
                                    onNotice('ลบรายการความรู้แล้ว');
                                  });
                                }}
                              >
                                <Trash2 size={14} />
                              </button>
                            </div>
                          </div>

                          <div className="knowledge-item-meta">
                            {item.reason && (
                              <span className="knowledge-reason-pill">{item.reason}</span>
                            )}
                            <span className="rail-count">{item.sourceType || 'web'}</span>
                          </div>

                          {(item.fetchStatus === 'failed' ||
                            item.fetchStatus === 'partial' ||
                            item.fetchStatus === 'empty' ||
                            Boolean(item.fetchError)) && (
                            <div className="k-fetch-warning" role="status">
                              <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
                              <div>
                                <strong>
                                  {item.fetchStatus === 'partial'
                                    ? 'อ่านเนื้อหาได้ไม่ครบ'
                                    : item.fetchStatus === 'empty'
                                      ? 'ไม่พบข้อความที่อ่านได้'
                                      : 'ดึงเนื้อหาไม่สำเร็จ'}
                                  :
                                </strong>{' '}
                                <span>
                                  {item.fetchError ||
                                    'ไม่สามารถอ่านเนื้อหาอัตโนมัติได้ สามารถวาง Quick Clip เพิ่มเองได้'}
                                </span>
                              </div>
                            </div>
                          )}

                          {/* Tier-1 Beginner-Friendly 3-Box Explainer */}
                          {has3Box ? (
                            <div className="k-explainer-grid">
                              {item.whatIsIt && (
                                <div className="k-explainer-box is-what">
                                  <span className="k-explainer-label">คืออะไร</span>
                                  <p>{item.whatIsIt}</p>
                                </div>
                              )}
                              {item.keyPoints && item.keyPoints.length > 0 && (
                                <div className="k-explainer-box is-points">
                                  <span className="k-explainer-label">ประเด็นสำคัญ</span>
                                  <ul>
                                    {item.keyPoints.map((pt, idx) => (
                                      <li key={idx}>{pt}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              {item.howToApply && (
                                <div className="k-explainer-box is-apply">
                                  <span className="k-explainer-label">เอาไปใช้กับงานเราได้ยังไง</span>
                                  <p>{item.howToApply}</p>
                                </div>
                              )}
                            </div>
                          ) : (
                            item.summary && (
                              <div className="knowledge-summary-box">{item.summary}</div>
                            )
                          )}

                          {/* Tags + Suggested Project */}
                          {((item.tags && item.tags.length > 0) || showSuggest) && (
                            <div className="k-tags-row">
                              {(item.tags || []).map((tag) => (
                                <span key={tag} className="k-tag-chip">
                                  #{tag}
                                </span>
                              ))}
                              {showSuggest && (
                                <button
                                  type="button"
                                  className="k-suggest-chip"
                                  onClick={() => {
                                    void apiMoveItem(
                                      'knowledge',
                                      item.id,
                                      `project:${suggestedSlug}`
                                    ).then(() => {
                                      onNotice(`ย้ายเข้าโปรเจค ${suggestedSlug} แล้ว`);
                                      void loadKnowledge();
                                    });
                                  }}
                                >
                                  แนะนำย้ายเข้า: {suggestedSlug}
                                </button>
                              )}
                            </div>
                          )}

                          {/* Provenance */}
                          {item.provenance && (
                            <div className="k-provenance">
                              สรุปโดย {item.provenance.provider}
                              {item.provenance.model ? ` · ${item.provenance.model}` : ''}
                            </div>
                          )}

                          {/* Action Buttons Row */}
                          <div className="k-card-actions">
                            <button
                              type="button"
                              className="v5-btn k-mini-btn"
                              disabled={isSummarizing}
                              onClick={() => void handleSummarizeItem(item)}
                            >
                              <Sparkles size={12} /> {isSummarizing ? 'กำลังย่อย…' : 'ย่อยด้วย AI'}
                            </button>

                            {item.url &&
                              (item.fetchStatus === 'failed' ||
                                item.fetchStatus === 'partial' ||
                                item.fetchStatus === 'empty' ||
                                !item.content) && (
                              <button
                                type="button"
                                className="v5-btn k-mini-btn"
                                disabled={isFetching}
                                onClick={() => void handleRefetchItem(item)}
                              >
                                <RefreshCw size={12} /> {isFetching ? 'กำลังดึง…' : 'ดึงเนื้อหา'}
                              </button>
                            )}

                            <button
                              type="button"
                              className={`v5-btn k-mini-btn ${isPinned ? 'is-pinned' : ''}`}
                              onClick={() => void handlePinToBoard(item)}
                            >
                              <Pin size={12} /> {isPinned ? '✓ แปะแล้ว' : 'แปะขึ้นกระดาน'}
                            </button>

                            {item.content && (
                              <button
                                type="button"
                                className="v5-btn k-mini-btn"
                                onClick={() =>
                                  setExpandedContents((prev) => ({
                                    ...prev,
                                    [item.id]: !prev[item.id]
                                  }))
                                }
                              >
                                {showContent ? 'ซ่อนต้นฉบับ' : 'ดูเนื้อหาต้นฉบับ'}
                              </button>
                            )}
                          </div>

                          {item.content && showContent && (
                            <pre className="k-raw-content">{item.content}</pre>
                          )}
                        </article>
                      );
                    })}
                  </div>
                </section>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
