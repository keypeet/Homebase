// HTTP client for the local Homebase FastAPI backend (127.0.0.1:4985).
// Same-origin in production (served by FastAPI) and proxied via Vite in dev.

export interface NoteMeta {
  name: string;
  path: string;
  scope?: string;
  projectSlug: string;
  createdAt: number;
  updatedAt: number;
}

export interface ProjectMeta {
  slug: string;
  name: string;
  path: string;
  createdAt: number;
  repoPath: string | null;
  repoPaths?: string[];
  glossary: string[];
  hidden?: boolean;
  defaultVisibility?: 'local_only' | 'shareable';
  notes: NoteMeta[];
}

export function normalizeRepoPaths(input?: string[] | string | null): string[] {
  const rawList = Array.isArray(input) ? input : typeof input === 'string' ? [input] : [];
  const result: string[] = [];
  const seen = new Set<string>();
  for (const raw of rawList) {
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const key = trimmed.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    result.push(trimmed);
  }
  return result;
}

export function getProjectRepoPaths(project: Pick<ProjectMeta, 'repoPath' | 'repoPaths'>): string[] {
  if (Array.isArray(project.repoPaths)) {
    return normalizeRepoPaths(project.repoPaths);
  }
  return normalizeRepoPaths(project.repoPath);
}

export interface ScratchMeta {
  id: string;
  title: string;
  path: string;
  scope?: string;
  createdAt: number;
  updatedAt: number;
}

export interface ScratchDoc extends ScratchMeta {
  content: string;
}

export interface ClosedItem {
  id: string;
  itemType: 'card' | 'note' | 'scratch';
  scope: string;
  title: string;
  reason: string;
  assignee: string;
  note: string;
  snapshot: Record<string, unknown>;
  closedAt: number;
  restored: boolean;
  restoredAt: number | null;
}

export type AiEffortLevel = 'low' | 'medium' | 'high' | 'xhigh' | 'max';

export interface AiRoleConfig {
  provider: string;
  model: string;
  effort: AiEffortLevel;
}

export interface BackendSettings {
  appearance: {
    themeMode: 'light' | 'dark' | 'system';
    accentColor: string;
    fontFamily: string;
    fontSize: number;
  };
  aiDefaults: {
    insights: AiRoleConfig;
    meetings: AiRoleConfig;
    knowledge: AiRoleConfig;
    assistant: AiRoleConfig;
  };
  backup: {
    enabled: boolean;
    destination: string;
    keepDaily: number;
    keepWeekly: number;
  };
  privacy: {
    defaultMeetingVisibility: 'local_only' | 'shareable';
    redactPiiOnCloud: boolean;
    anonymousMode?: boolean;
  };
  sync?: {
    autoSyncEnabled?: boolean;
    schedule?: {
      enabled?: boolean;
      time?: string;
      runAtLogon?: boolean;
      steps?: {
        scanRepos?: boolean;
        aiInsights?: boolean;
        refreshProfile?: boolean;
        backup?: boolean;
      };
    };
  };
  meetingsWatch?: {
    enabled?: boolean;
    watchPath?: string;
    sourceApp?: string;
  };
}

export interface BoardColumn {
  id: string;
  title: string;
}

export interface BoardAttachment {
  id: string;
  kind: 'note' | 'meeting' | 'url' | 'knowledge';
  label: string;
  target: string;
  date?: string;
}

export interface BoardCard {
  id: string;
  columnId: string;
  text: string;
  color: string;
  x?: number;
  y?: number;
  links?: BoardAttachment[];
  createdAt?: number;
  updatedAt?: number;
  isNew?: boolean;
}

export interface BoardData {
  mode: 'pinboard' | 'columns';
  columns: BoardColumn[];
  cards: BoardCard[];
  customColors: string[];
  updatedAt?: number;
}

export interface InsightsProvenance {
  provider: string;
  model: string;
  effort: string;
  prompt_version: string;
  generated_at: string;
  source_hash: string;
}

export interface InsightsRepoSummary {
  path: string;
  exists: boolean;
  branch: string;
  commitCount: number;
  latestCommit: string;
}

export interface InsightsSummary {
  notesCount: number;
  meetingsCount: number;
  knowledgeCount: number;
  unreadKnowledgeCount: number;
  recentNoteTitles: string[];
  recentMeetingSummaries: Array<{ id: string; title: string; summary: string }>;
  recentKnowledgeSummaries: Array<{ id: string; title: string; summary: string }>;
  repoSummary?: InsightsRepoSummary[];
  aiStatus?: string;
  aiError?: string | null;
  aiSummary?: string;
  highlights?: string[];
  pendingTasks?: string[];
  nextActions?: string[];
}

export interface InsightsDoc {
  scope: string;
  summary: InsightsSummary;
  provenance: InsightsProvenance;
}

export interface SmartSyncResult {
  scope: string;
  status: string;
  tokensUsed: number;
  source_hash: string;
  error?: string;
  insights?: InsightsDoc;
}

export interface NightlyHealth {
  status: 'never' | 'ok' | 'warning' | 'error';
  date: string;
  startedAt: string;
  finishedAt: string;
  trigger: string;
  ranSteps: string[];
  failedSteps: string[];
  pendingAiScopes: Array<{ scope: string; error: string }>;
  stepResults: Record<string, Record<string, unknown>>;
  message: string;
  skipped?: boolean;
  skipReason?: string;
}

export interface NightlyTaskStatus {
  supported: boolean;
  registered: boolean;
  scheduledTime?: string | null;
  state?: string;
  nextRunTime?: string | null;
  lastRunTime?: string | null;
  lastTaskResult?: number | null;
  error?: string;
}

export interface NightlyStatusResponse {
  health: NightlyHealth;
  task: NightlyTaskStatus;
  logTail: string;
}

export interface AssistantQueryResponse {
  query: string;
  scope: string;
  provider: string;
  model: string;
  filteredLocalOnlyMeetings: number;
  redacted: boolean;
  sources: {
    notes: Array<{ title: string; path: string; scope: string }>;
    noteHits: Array<{ title: string; path: string; snippet: string }>;
    meetings: Array<{ id: string; title: string; summary: string; visibility: string }>;
    knowledge: Array<{ id: string; title: string; summary: string }>;
  };
}

export interface MeetingSegment {
  id?: string;
  start?: number;
  end?: number;
  timestamp?: string;
  speakerId?: string;
  speakerName?: string;
  speaker?: string;
  text: string;
  asrText?: string;
}

export interface MeetingKeyframe {
  id?: string;
  kind?: 'frame' | 'ocr';
  timestamp?: string;
  timeSec?: number;
  imageUrl?: string;
  caption?: string;
  ocrText?: string;
  ocrStatus?: 'pending' | 'done' | 'failed' | 'unavailable';
  ocrEngine?: 'openthai' | 'typhoon';
  ocrError?: string;
  region?: { x: number; y: number; w: number; h: number };
}

export interface MediaVideoItem {
  path: string;
  name: string;
  folder: string;
  size: number;
  modifiedAt: number;
}

export interface MeetingParticipant {
  speakerId?: string;
  name: string;
  nickname?: string;
  email?: string;
}

export interface MeetingActionItem {
  id?: string;
  text: string;
  assignee?: string;
  done?: boolean;
}

export interface MeetingErrorState {
  code: 'large_file' | 'asr_interrupted' | 'model_offline' | 'generic';
  message: string;
  detail?: string;
  canResume?: boolean;
  fileSizeGb?: number;
}

export interface MeetingRecord {
  id: string;
  scope: string;
  title: string;
  date: string;
  startTime: string;
  endTime: string;
  visibility: 'local_only' | 'shareable';
  participants: MeetingParticipant[];
  summary: string;
  actionItems: MeetingActionItem[];
  keyframes?: MeetingKeyframe[];
  audioUrl?: string;
  videoPath?: string;
  status?: string;
  errorState?: MeetingErrorState | null;
  provenance?: InsightsProvenance | null;
  segments?: MeetingSegment[];
  bucket?: 'inbox' | 'broken';
  createdAt: number;
  updatedAt: number;
}

export interface DiarizedSpeaker {
  id: string;
  talkSec: number;
  share: number;
  isMe: boolean;
  name?: string;
  voiceprintId?: string;
  matchScore?: number;
  suggestedVoiceprintId?: string;
  suggestedName?: string;
  canRemember?: boolean;
}

export interface DiarizationTurn {
  speakerId: string;
  start: number;
  end: number;
}

export interface MeetingDiarization {
  status: 'none' | 'running' | 'done' | 'failed' | 'unavailable';
  error?: string;
  durationSec?: number;
  elapsedSec?: number;
  micTrack?: number | null;
  voiceprints?: 'done' | 'unavailable';
  speakers?: DiarizedSpeaker[];
  turns?: DiarizationTurn[];
}

export interface MeetingAsr {
  status: 'none' | 'running' | 'done' | 'failed' | 'unavailable';
  error?: string;
  device?: string;
  durationSec?: number;
  elapsedSec?: number;
  segmentCount?: number;
  termFixes?: number;
  piecesDone?: number;
  pieces?: number;
}

export interface MeetingHistorySnapshot {
  name: string;
  path: string;
  savedAt: number;
}

export interface KnowledgeItem {
  id: string;
  scope: string;
  title: string;
  url: string;
  sourceType: string;
  reason: string;
  summary: string;
  content?: string;
  whatIsIt?: string;
  keyPoints?: string[];
  howToApply?: string;
  tags?: string[];
  suggestedProject?: string;
  assetPath?: string;
  fetchStatus?: string;
  fetchError?: string;
  summarizeError?: string;
  read: boolean;
  date: string;
  provenance?: InsightsProvenance | null;
  createdAt: number;
  updatedAt: number;
}

export interface KnowledgeDigest {
  date: string;
  interestHeadline: string;
  digestMarkdown: string;
  digestBody?: string;
  interestSignals: string[];
  itemCount: number;
  itemIds: string[];
  provenance?: InsightsProvenance | null;
}

export interface CliModelChoice {
  id: string;
  label?: string;
  tier?: string;
}

export interface CliInfo {
  name: string;
  label: string;
  type: 'local' | 'cloud';
  available: boolean;
  executable: string | null;
  efforts: string[];
  defaultEffort?: string;
  defaultModel?: string;
  heavyModel?: string;
  hidden?: boolean;
  models: Array<string | CliModelChoice>;
}

export interface CliCache {
  discoveredAt: number;
  clis: Record<string, CliInfo>;
}

export interface VoiceprintItem {
  id: string;
  name: string;
  nickname: string;
  email: string;
  embedding: number[];
  projects: string[];
  createdAt: number;
  updatedAt: number;
}

export interface ContactItem {
  id: string;
  name: string;
  nickname: string;
  email: string;
  createdAt: number;
  updatedAt: number;
}

export interface SnapshotMeta {
  path: string;
  savedAt: number;
}

export interface SearchHit {
  path: string;
  projectSlug: string;
  projectName: string;
  title: string;
  snippet: string;
  updatedAt: number;
}

export interface HealthInfo {
  status: string;
  version: string;
  pid?: number;
  startedAt?: number;
  codeMtime?: number;
  distMtime?: number;
  dataRoot: string;
  legacyNotesAvailable: boolean;
  legacyNotesPath: string;
  modules: Record<string, string>;
}

export function formatErrorMessage(err: unknown, fallback: string): string {
  const detail = err instanceof Error ? err.message.trim() : '';
  return detail && detail !== fallback ? `${fallback}: ${detail}` : fallback;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

function jsonInit(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  };
}

export function apiHealth(): Promise<HealthInfo> {
  return requestJson<HealthInfo>('/api/health');
}

export function apiListProjects(): Promise<{ dataRoot: string; projects: ProjectMeta[] }> {
  return requestJson('/api/projects');
}

export function apiCreateProject(
  name: string,
  repoPaths?: string[] | string | null
): Promise<ProjectMeta> {
  const normalized = normalizeRepoPaths(repoPaths);
  return requestJson(
    '/api/projects',
    jsonInit('POST', { name, repoPaths: normalized, repoPath: normalized[0] ?? null })
  );
}

export function apiUpdateProject(
  slug: string,
  patch: {
    name?: string;
    repoPath?: string | null;
    repoPaths?: string[];
    glossary?: string[];
    hidden?: boolean;
    defaultVisibility?: 'local_only' | 'shareable';
  }
): Promise<ProjectMeta> {
  return requestJson(`/api/projects/${encodeURIComponent(slug)}`, jsonInit('PATCH', patch));
}

export function apiDeleteProject(slug: string): Promise<{ deleted: boolean }> {
  return requestJson(`/api/projects/${encodeURIComponent(slug)}`, { method: 'DELETE' });
}

export function apiListNotes(scope = 'all', includeHidden = false): Promise<{ notes: NoteMeta[] }> {
  const params = new URLSearchParams({ scope, includeHidden: String(includeHidden) });
  return requestJson(`/api/notes?${params.toString()}`);
}

export function apiCreateNote(projectSlug?: string, title?: string, scope?: string): Promise<NoteMeta> {
  return requestJson(
    '/api/notes',
    jsonInit('POST', { projectSlug: projectSlug ?? null, title: title ?? null, scope: scope ?? null })
  );
}

export function apiReadNote(path: string): Promise<NoteMeta & { content: string }> {
  return requestJson(`/api/notes/read?path=${encodeURIComponent(path)}`);
}

export function apiWriteNote(
  path: string,
  content: string,
  options?: { mustExist?: boolean; historyIntervalMin?: number; historyKeep?: number }
): Promise<{ saved: boolean; reason?: string; path: string; updatedAt?: number }> {
  return requestJson(
    '/api/notes/write',
    jsonInit('POST', {
      path,
      content,
      mustExist: options?.mustExist ?? true,
      historyIntervalMin: options?.historyIntervalMin ?? 5,
      historyKeep: options?.historyKeep ?? 30
    })
  );
}

export function apiRenameNote(path: string, newTitle: string): Promise<NoteMeta> {
  return requestJson('/api/notes/rename', jsonInit('POST', { path, newTitle }));
}

export function apiMoveNote(
  path: string,
  targetProjectSlug?: string,
  targetScope?: string
): Promise<NoteMeta> {
  return requestJson(
    '/api/notes/move',
    jsonInit('POST', { path, targetProjectSlug: targetProjectSlug ?? null, targetScope: targetScope ?? null })
  );
}

export function apiMoveItem(
  itemType: 'note' | 'meeting' | 'knowledge',
  idOrPath: string,
  targetScope: string
): Promise<unknown> {
  return requestJson('/api/move', jsonInit('POST', { itemType, idOrPath, targetScope }));
}

export function apiDeleteNote(path: string): Promise<{ deleted: boolean }> {
  return requestJson('/api/notes/delete', jsonInit('POST', { path }));
}

export function apiListHistory(path: string): Promise<{ snapshots: SnapshotMeta[] }> {
  return requestJson(`/api/notes/history?path=${encodeURIComponent(path)}`);
}

export function apiReadHistory(path: string): Promise<{ path: string; content: string }> {
  return requestJson(`/api/notes/history/read?path=${encodeURIComponent(path)}`);
}

export function apiSaveHistory(path: string, content: string, keep = 30): Promise<{ saved: boolean }> {
  return requestJson('/api/notes/history/save', jsonInit('POST', { path, content, keep }));
}

export async function apiUploadAsset(notePath: string, file: File): Promise<string> {
  const form = new FormData();
  form.append('notePath', notePath);
  form.append('file', file, file.name || 'image.png');
  const data = await requestJson<{ relativePath: string }>('/api/notes/assets', {
    method: 'POST',
    body: form
  });
  return data.relativePath;
}

export function assetImageUrl(notePath: string, rel: string): string {
  return `/api/notes/assets/file?notePath=${encodeURIComponent(notePath)}&rel=${encodeURIComponent(rel)}`;
}

export function apiInlineImages(path: string, content: string): Promise<{ content: string }> {
  return requestJson('/api/notes/inline-images', jsonInit('POST', { path, content }));
}

export function apiSearch(query: string, projectSlug?: string): Promise<{ results: SearchHit[] }> {
  const params = new URLSearchParams({ q: query });
  if (projectSlug) params.set('project', projectSlug);
  return requestJson(`/api/search?${params.toString()}`);
}

export function apiLoadSession<T>(): Promise<{ session: T | null }> {
  return requestJson('/api/session');
}

export function apiSaveSession(payload: unknown): Promise<{ saved: boolean }> {
  return requestJson('/api/session', jsonInit('PUT', payload));
}

export function apiImportLegacy(sourceDir?: string): Promise<{
  importedProjects: number;
  importedNotes: number;
  source: string;
}> {
  return requestJson('/api/import-legacy', jsonInit('POST', { sourceDir: sourceDir ?? null }));
}

export function apiListScratches(): Promise<{ scratches: ScratchMeta[] }> {
  return requestJson('/api/scratches');
}

export function apiCreateScratch(
  title?: string,
  content = '',
  scope?: string
): Promise<ScratchDoc> {
  return requestJson(
    '/api/scratches',
    jsonInit('POST', { title: title ?? null, content, scope: scope ?? null })
  );
}

export function apiPickFolder(
  initialPath?: string | null
): Promise<{ path: string | null; cancelled: boolean }> {
  return requestJson(
    '/api/system/pick-folder',
    jsonInit('POST', { initialPath: initialPath ?? null })
  );
}

export function apiReadScratch(scratchId: string): Promise<ScratchDoc> {
  return requestJson(`/api/scratches/${encodeURIComponent(scratchId)}`);
}

export function apiUpdateScratch(scratchId: string, content: string, title?: string): Promise<ScratchDoc> {
  return requestJson(
    `/api/scratches/${encodeURIComponent(scratchId)}`,
    jsonInit('PUT', { content, title: title ?? null })
  );
}

export function apiDeleteScratch(scratchId: string): Promise<{ deleted: boolean }> {
  return requestJson(`/api/scratches/${encodeURIComponent(scratchId)}`, { method: 'DELETE' });
}

export function apiPromoteScratch(
  scratchId: string,
  targetScope = 'general',
  title?: string,
  keepScratch = false
): Promise<{ note: NoteMeta & { content: string }; deletedScratch: boolean }> {
  return requestJson(
    `/api/scratches/${encodeURIComponent(scratchId)}/promote`,
    jsonInit('POST', { targetScope, title: title ?? null, keepScratch })
  );
}

export function apiListClosedItems(scope?: string): Promise<{ items: ClosedItem[] }> {
  const qs = scope ? `?scope=${encodeURIComponent(scope)}` : '';
  return requestJson(`/api/closed-items${qs}`);
}

export function apiRecordClosedItem(payload: {
  itemType: 'card' | 'note' | 'scratch';
  scope: string;
  title: string;
  reason: string;
  assignee?: string;
  note?: string;
  snapshot?: Record<string, unknown>;
}): Promise<ClosedItem> {
  return requestJson('/api/closed-items', jsonInit('POST', payload));
}

export function apiRestoreClosedItem(itemId: string): Promise<{ item: ClosedItem }> {
  return requestJson(`/api/closed-items/${encodeURIComponent(itemId)}/restore`, jsonInit('POST', {}));
}

export function apiGetSettings(): Promise<{ settings: BackendSettings; cliCache: CliCache | null }> {
  return requestJson('/api/settings');
}

export function apiUpdateSettings(patch: Record<string, unknown>): Promise<{ settings: BackendSettings }> {
  return requestJson('/api/settings', jsonInit('PUT', patch));
}

export function apiDiscoverClis(): Promise<CliCache> {
  return requestJson('/api/cli/discover', jsonInit('POST', {}));
}

export function apiSmartSync(body: {
  scope?: string;
  force?: boolean;
  provider?: string;
  model?: string;
  effort?: string;
  runAi?: boolean;
  includeRepoContext?: boolean;
} = {}): Promise<{
  results: SmartSyncResult[];
}> {
  return requestJson('/api/sync/smart', jsonInit('POST', body));
}

export function apiGetNightlyStatus(): Promise<NightlyStatusResponse> {
  return requestJson('/api/nightly/status');
}

export function apiRunNightly(body: {
  steps?: string[];
  retryFailed?: boolean;
  force?: boolean;
} = {}): Promise<{ health: NightlyHealth; logTail: string }> {
  return requestJson('/api/nightly/run', jsonInit('POST', body));
}

export function apiRegisterNightlyTask(body: {
  time?: string;
  runAtLogon?: boolean;
} = {}): Promise<{ task: NightlyTaskStatus }> {
  return requestJson('/api/nightly/task/register', jsonInit('POST', body));
}

export function apiUnregisterNightlyTask(): Promise<{ task: NightlyTaskStatus }> {
  return requestJson('/api/nightly/task/unregister', jsonInit('POST', {}));
}

export function apiGetBoard(scope = 'general'): Promise<BoardData> {
  const normalized = scope === 'all' ? 'general' : scope;
  return requestJson(`/api/board?scope=${encodeURIComponent(normalized)}`);
}

export function apiSaveBoard(scope: string, payload: BoardData): Promise<BoardData> {
  const normalized = scope === 'all' ? 'general' : scope;
  return requestJson(`/api/board?scope=${encodeURIComponent(normalized)}`, jsonInit('PUT', payload));
}

export function apiQueryAssistant(body: {
  query: string;
  scope?: string;
  includeAllScopes?: boolean;
  provider?: string;
  model?: string;
  allowLocalOnly?: boolean;
}): Promise<AssistantQueryResponse> {
  return requestJson('/api/assistant/query', jsonInit('POST', body));
}

export function apiRunBackup(body: {
  destination?: string;
  keepDaily?: number;
  keepWeekly?: number;
}): Promise<{ backedUpFiles: number; skippedFiles: number; dailyPath: string; timestamp: string }> {
  return requestJson('/api/backup/run', jsonInit('POST', body));
}

export function apiRebuildIndex(): Promise<{ rebuilt: boolean; indexedNotes: number }> {
  return requestJson('/api/index/rebuild', jsonInit('POST', {}));
}

export function apiListVoiceprints(): Promise<{ voiceprints: VoiceprintItem[] }> {
  return requestJson('/api/voiceprints');
}

export function apiCreateVoiceprint(payload: {
  name: string;
  nickname?: string;
  email?: string;
  embedding?: number[];
}): Promise<VoiceprintItem> {
  return requestJson('/api/voiceprints', jsonInit('POST', payload));
}

export function apiUpdateVoiceprint(
  vpId: string,
  payload: Partial<Pick<VoiceprintItem, 'name' | 'nickname' | 'email'>>
): Promise<VoiceprintItem> {
  return requestJson(`/api/voiceprints/${encodeURIComponent(vpId)}`, jsonInit('PATCH', payload));
}

export function apiDeleteVoiceprint(vpId: string): Promise<{ deleted: boolean; id: string }> {
  return requestJson(`/api/voiceprints/${encodeURIComponent(vpId)}`, { method: 'DELETE' });
}

export function apiListContacts(): Promise<{ contacts: ContactItem[] }> {
  return requestJson('/api/contacts');
}

export function apiUpsertContact(payload: {
  id?: string;
  name: string;
  nickname?: string;
  email?: string;
}): Promise<ContactItem> {
  return requestJson('/api/contacts', jsonInit('POST', payload));
}

export function apiDeleteContact(contactId: string): Promise<{ deleted: boolean }> {
  return requestJson(`/api/contacts/${encodeURIComponent(contactId)}`, { method: 'DELETE' });
}

export function apiListMeetings(
  scope = 'all',
  options?: number | { limit?: number; offset?: number; q?: string; includeHidden?: boolean }
): Promise<{
  items: MeetingRecord[];
  total: number;
  limit: number;
  offset: number;
  inboxItems?: MeetingRecord[];
  brokenItems?: MeetingRecord[];
}> {
  const opts = typeof options === 'number' ? { limit: options } : options ?? {};
  const params = new URLSearchParams({
    scope,
    limit: String(opts.limit ?? 20),
    offset: String(opts.offset ?? 0)
  });
  if (opts.q) params.set('q', opts.q);
  if (opts.includeHidden) params.set('includeHidden', 'true');
  return requestJson(`/api/meetings?${params.toString()}`);
}

export function apiCreateMeeting(payload: Partial<MeetingRecord>): Promise<MeetingRecord> {
  return requestJson('/api/meetings', jsonInit('POST', payload));
}

export function apiGetMeeting(meetingId: string): Promise<MeetingRecord> {
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}`);
}

export function apiUpdateMeeting(
  meetingId: string,
  patch: Partial<MeetingRecord>
): Promise<MeetingRecord> {
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}`, jsonInit('PATCH', patch));
}

export function apiDeleteMeeting(meetingId: string): Promise<{ deleted: boolean }> {
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}`, { method: 'DELETE' });
}

export function apiUpdateMeetingTranscript(
  meetingId: string,
  segments: MeetingSegment[],
  reason = 'edit'
): Promise<MeetingRecord> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/transcript`,
    jsonInit('PUT', { segments, reason })
  );
}

export function apiRenameMeetingSpeaker(
  meetingId: string,
  oldSpeakerId: string,
  newName: string,
  newSpeakerId?: string
): Promise<MeetingRecord> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/rename-speaker`,
    jsonInit('POST', { oldSpeakerId, newName, newSpeakerId })
  );
}

export function apiListMeetingHistory(
  meetingId: string
): Promise<{ snapshots: MeetingHistorySnapshot[] }> {
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}/history`);
}

export function apiAddMeetingCapture(
  meetingId: string,
  image: Blob,
  timeSec: number,
  kind: 'frame' | 'ocr',
  region?: { x: number; y: number; w: number; h: number }
): Promise<MeetingRecord> {
  const form = new FormData();
  form.append('file', image, 'capture.png');
  form.append('timeSec', String(timeSec));
  form.append('kind', kind);
  if (region) form.append('region', JSON.stringify(region));
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}/captures`, {
    method: 'POST',
    body: form
  });
}

export function apiDeleteMeetingKeyframe(
  meetingId: string,
  keyframeId: string
): Promise<MeetingRecord> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/keyframes/${encodeURIComponent(keyframeId)}`,
    { method: 'DELETE' }
  );
}

export function apiRerunKeyframeOcr(
  meetingId: string,
  keyframeId: string,
  engine: 'openthai' | 'typhoon' = 'openthai'
): Promise<MeetingRecord> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/keyframes/${encodeURIComponent(keyframeId)}/ocr`,
    jsonInit('POST', { engine })
  );
}

export function apiGetMeetingDiarization(meetingId: string): Promise<MeetingDiarization> {
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}/diarization`);
}

export function apiStartMeetingDiarization(meetingId: string): Promise<MeetingDiarization> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/diarize`,
    jsonInit('POST', {})
  );
}

export function apiGetMeetingAsr(meetingId: string): Promise<MeetingAsr> {
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}/asr`);
}

export function apiStartMeetingAsr(meetingId: string): Promise<MeetingAsr> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/transcribe`,
    jsonInit('POST', {})
  );
}

export function apiFixMeetingTerms(
  meetingId: string
): Promise<{ edits: number; glossaryCount: number; meeting: MeetingRecord }> {
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}/fix-terms`, {
    method: 'POST'
  });
}

export function apiSummarizeMeeting(
  meetingId: string,
  payload: { provider?: string; model?: string; effort?: string } = {}
): Promise<MeetingRecord> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/summarize`,
    jsonInit('POST', payload)
  );
}

export function apiScanWatchFolder(): Promise<{
  ingested: MeetingRecord[];
  broken: MeetingRecord[];
  skipped: number;
  warning: string | null;
}> {
  return requestJson('/api/meetings/watch/scan', { method: 'POST' });
}

export function apiConfirmInboxMeeting(
  meetingId: string,
  targetScope: string
): Promise<{ meeting: MeetingRecord; confirmedBy: string }> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/confirm`,
    jsonInit('POST', { targetScope })
  );
}

export function apiDismissInboxMeeting(
  meetingId: string
): Promise<{ dismissed: boolean; id: string; restoredPath?: string | null }> {
  return requestJson(`/api/meetings/${encodeURIComponent(meetingId)}/dismiss`, {
    method: 'POST'
  });
}

export function apiNameMeetingSpeaker(
  meetingId: string,
  speakerId: string,
  payload: { name: string; remember?: boolean; voiceprintId?: string }
): Promise<MeetingDiarization> {
  return requestJson(
    `/api/meetings/${encodeURIComponent(meetingId)}/diarization/speakers/${encodeURIComponent(speakerId)}`,
    jsonInit('POST', payload)
  );
}

export function apiListMediaVideos(): Promise<{ root: string; items: MediaVideoItem[] }> {
  return requestJson('/api/media/videos');
}

export function mediaFileUrl(path: string): string {
  return `/api/media/file?path=${encodeURIComponent(path)}`;
}

export function apiListKnowledge(
  scope = 'all',
  filters?: { read?: boolean; date?: string; dateFrom?: string; dateTo?: string }
): Promise<{ items: KnowledgeItem[] }> {
  const params = new URLSearchParams({ scope });
  if (filters?.read !== undefined) params.set('read', String(filters.read));
  if (filters?.date) params.set('date', filters.date);
  if (filters?.dateFrom) params.set('dateFrom', filters.dateFrom);
  if (filters?.dateTo) params.set('dateTo', filters.dateTo);
  return requestJson(`/api/knowledge?${params.toString()}`);
}

export function apiCreateKnowledge(payload: Partial<KnowledgeItem>): Promise<KnowledgeItem> {
  return requestJson('/api/knowledge', jsonInit('POST', payload));
}

export function apiUpdateKnowledge(
  itemId: string,
  patch: Partial<KnowledgeItem>
): Promise<KnowledgeItem> {
  return requestJson(`/api/knowledge/${encodeURIComponent(itemId)}`, jsonInit('PATCH', patch));
}

export function apiDeleteKnowledge(itemId: string): Promise<{ deleted: boolean }> {
  return requestJson(`/api/knowledge/${encodeURIComponent(itemId)}`, { method: 'DELETE' });
}

export function apiCaptureKnowledge(payload: {
  scope?: string;
  url?: string;
  title?: string;
  reason?: string;
  content?: string;
  summary?: string;
  date?: string;
  fetchUrl?: boolean;
  summarize?: boolean;
}): Promise<KnowledgeItem> {
  return requestJson('/api/knowledge/capture', jsonInit('POST', payload));
}

export function apiUploadKnowledge(
  file: File,
  opts?: { scope?: string; title?: string; reason?: string; summarize?: boolean }
): Promise<KnowledgeItem> {
  const form = new FormData();
  form.append('file', file, file.name || 'upload.bin');
  if (opts?.scope) form.append('scope', opts.scope);
  if (opts?.title) form.append('title', opts.title);
  if (opts?.reason) form.append('reason', opts.reason);
  if (opts?.summarize) form.append('summarize', 'true');
  return requestJson('/api/knowledge/upload', {
    method: 'POST',
    body: form
  });
}

export function apiFetchKnowledgeContent(itemId: string): Promise<KnowledgeItem> {
  return requestJson(`/api/knowledge/${encodeURIComponent(itemId)}/fetch`, { method: 'POST' });
}

export function apiSummarizeKnowledge(
  itemId: string,
  opts?: { provider?: string; model?: string; effort?: string }
): Promise<KnowledgeItem> {
  return requestJson(
    `/api/knowledge/${encodeURIComponent(itemId)}/summarize`,
    jsonInit('POST', opts || {})
  );
}

export function apiListKnowledgeDigests(filters?: {
  dateFrom?: string;
  dateTo?: string;
}): Promise<{ digests: KnowledgeDigest[] }> {
  const params = new URLSearchParams();
  if (filters?.dateFrom) params.set('dateFrom', filters.dateFrom);
  if (filters?.dateTo) params.set('dateTo', filters.dateTo);
  const qs = params.toString();
  return requestJson(`/api/knowledge/digests${qs ? `?${qs}` : ''}`);
}

export function apiGenerateKnowledgeDigest(
  dateStr: string,
  opts?: { scope?: string; provider?: string; model?: string; effort?: string }
): Promise<KnowledgeDigest> {
  return requestJson(
    `/api/knowledge/digests/${encodeURIComponent(dateStr)}/generate`,
    jsonInit('POST', opts || {})
  );
}

// ---------- Personal Brain & Living Profile (Phase 4) ----------

export interface InterestTopic {
  topic: string;
  count: number;
  generalCount: number;
  projectCount: number;
  projects: string[];
  kind: 'general_emerging' | 'project_active' | 'mixed';
}

export interface MonthlyInterestSnapshot {
  period: string;
  generatedAt: string;
  counts: {
    notes: number;
    meetings: number;
    knowledge: number;
    digests: number;
  };
  generalVsProject: {
    general: { notes: number; meetings: number; knowledge: number };
    projects: Record<
      string,
      { name: string; notes: number; meetings: number; knowledge: number }
    >;
  };
  topics: InterestTopic[];
  emergingGeneral: InterestTopic[];
}

export interface YearlyInterestMonth {
  month: string;
  notes: number;
  meetings: number;
  knowledge: number;
  digests: number;
  topTopics: string[];
}

export interface YearlyInterestSnapshot {
  year: string;
  generatedAt: string;
  months: YearlyInterestMonth[];
  totals: {
    notes: number;
    meetings: number;
    knowledge: number;
    digests: number;
  };
  topTopics: InterestTopic[];
  emergingGeneral: InterestTopic[];
}

export interface InterestsTimelineResponse {
  mode: 'monthly' | 'yearly';
  months?: MonthlyInterestSnapshot[];
  year?: string;
  availableYears: string[];
  yearly?: YearlyInterestSnapshot | null;
}

export interface LivingProfileDoc {
  content: string;
  updatedAt: string;
}

export interface LivingProfileResponse {
  profileDir: string;
  activeProjectsContext: LivingProfileDoc;
  learningAndGrowth: LivingProfileDoc;
  availableMonths: string[];
  availableYears: string[];
}

export interface RefreshProfileResponse {
  refreshedAt: string;
  monthsWritten: number;
  yearsWritten: number;
  profileDir: string;
  latestMonth: string;
  latestYear: string;
  timeline: InterestsTimelineResponse;
  profile: LivingProfileResponse;
}

export function apiGetInterestsTimeline(
  mode: 'monthly' | 'yearly',
  year?: string
): Promise<InterestsTimelineResponse> {
  const params = new URLSearchParams({ mode });
  if (year) params.set('year', year);
  return requestJson(`/api/profile/interests?${params.toString()}`);
}

export function apiGetLivingProfile(): Promise<LivingProfileResponse> {
  return requestJson('/api/profile');
}

export function apiRefreshProfile(): Promise<RefreshProfileResponse> {
  return requestJson('/api/profile/refresh', { method: 'POST' });
}
