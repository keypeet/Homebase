import type { AiEffortLevel, CliCache } from './api';

export interface AiModelOption {
  id: string;
  label: string;
  tier?: 'fast' | 'balanced' | 'high' | 'smart' | 'local';
}

export interface AiProviderCatalogEntry {
  id: string;
  label: string;
  type: 'local' | 'cloud';
  defaultModel: string;
  heavyModel: string;
  efforts: AiEffortLevel[];
  defaultEffort?: AiEffortLevel;
  hidden?: boolean;
  models: AiModelOption[];
}

export const EFFORT_LABELS: Record<AiEffortLevel, string> = {
  low: 'เร็ว (Low)',
  medium: 'สมดุล (Medium)',
  high: 'ลึก (High)',
  xhigh: 'ลึกมาก (XHigh)',
  max: 'สูงสุด (Max)'
};

export const HEAVY_ROLES = new Set(['insights', 'meetings']);

export const AI_PROVIDER_CATALOG: AiProviderCatalogEntry[] = [
  {
    id: 'lms',
    label: 'LM Studio (Local ฟรี)',
    type: 'local',
    defaultModel: '',
    heavyModel: '',
    efforts: [],
    models: []
  },
  {
    id: 'agy',
    label: 'Antigravity (Gemini 4)',
    type: 'cloud',
    defaultModel: 'gemini-4-hydrogen',
    heavyModel: 'gemini-4-neon',
    efforts: ['low', 'medium', 'high', 'xhigh', 'max'],
    models: [
      { id: 'gemini-4-hydrogen', label: 'gemini-4-hydrogen (สมดุล — แนะนำงานทั่วไป)', tier: 'balanced' },
      { id: 'gemini-4-neon', label: 'gemini-4-neon (ฉลาดสูง — แนะนำสรุป/วิเคราะห์)', tier: 'smart' },
      { id: 'gemini-4-argon', label: 'gemini-4-argon (ระดับสูง)', tier: 'high' },
      { id: 'gemini-4-carbon', label: 'gemini-4-carbon (ระดับสูง)', tier: 'high' },
      { id: 'gemini-3.8-flash', label: 'gemini-3.8-flash (เร็ว ประหยัด)', tier: 'fast' }
    ]
  },
  {
    id: 'claude',
    label: 'Claude Code',
    type: 'cloud',
    defaultModel: 'sonnet',
    heavyModel: 'opus',
    efforts: ['low', 'medium', 'high', 'xhigh', 'max'],
    models: [
      { id: 'sonnet', label: 'sonnet (สมดุล — แนะนำงานทั่วไป)', tier: 'balanced' },
      { id: 'opus', label: 'opus (ฉลาดสูงสุด — แนะนำสรุป/วิเคราะห์)', tier: 'smart' },
      { id: 'haiku', label: 'haiku (เร็ว ประหยัด — ไม่เหมาะงานลึก)', tier: 'fast' }
    ]
  },
  {
    id: 'codex',
    label: 'Codex CLI (OpenAI)',
    type: 'cloud',
    defaultModel: 'gpt-5.6-sol',
    heavyModel: 'gpt-5.6-terra',
    efforts: ['low', 'medium', 'high', 'xhigh'],
    models: [
      { id: 'gpt-5.6-sol', label: 'gpt-5.6-sol (สมดุล — แนะนำงานทั่วไป)', tier: 'balanced' },
      { id: 'gpt-5.6-terra', label: 'gpt-5.6-terra (ฉลาดสูง — แนะนำสรุป/วิเคราะห์)', tier: 'smart' },
      { id: 'gpt-6-astra', label: 'gpt-6-astra (ฉลาดสูงสุด)', tier: 'smart' },
      { id: 'gpt-5.6-luna', label: 'gpt-5.6-luna (เร็ว ประหยัด)', tier: 'fast' },
      { id: 'gpt-6-luna', label: 'gpt-6-luna (เร็ว ประหยัด)', tier: 'fast' }
    ]
  },
  {
    id: 'grok',
    label: 'Grok CLI',
    type: 'cloud',
    defaultModel: 'grok-4.7',
    heavyModel: 'grok-4.7',
    efforts: ['low', 'medium', 'high', 'xhigh'],
    models: [
      { id: 'grok-4.7', label: 'grok-4.7 (ฉลาดสูงสุด — ค่าเริ่มต้น)', tier: 'smart' },
      { id: 'grok-4.6', label: 'grok-4.6 (รุ่นก่อนหน้า)', tier: 'balanced' }
    ]
  },
  {
    id: 'opencode',
    label: 'OpenCode',
    type: 'cloud',
    defaultModel: 'opencode-go/deepseek-v4.1-flash',
    heavyModel: 'opencode-go/deepseek-v4.1-flash',
    efforts: ['low', 'high', 'max'],
    defaultEffort: 'max',
    models: [
      { id: 'opencode-go/deepseek-v4.1-flash', label: 'DeepSeek V4.1 Flash (หลัก)', tier: 'balanced' },
      { id: 'opencode-go/glm-5.3-flash', label: 'GLM 5.3 Flash (คู่เทียบ)', tier: 'balanced' },
      { id: 'opencode-go/kimi-k3.2-flash', label: 'Kimi K3.2 Flash (สรุป/รีวิว แนะนำ #high)', tier: 'balanced' }
    ]
  },
  {
    id: 'gemini',
    label: 'Gemini CLI (เก่า)',
    type: 'cloud',
    defaultModel: 'gemini-2.5-flash',
    heavyModel: 'gemini-2.5-pro',
    efforts: [],
    hidden: true,
    models: [
      { id: 'gemini-2.5-pro', label: 'gemini-2.5-pro (ฉลาดสูง — CLI เก่า)', tier: 'smart' },
      { id: 'gemini-2.5-flash', label: 'gemini-2.5-flash (เร็ว ประหยัด — CLI เก่า)', tier: 'fast' }
    ]
  }
];

const CATALOG_MAP = new Map(AI_PROVIDER_CATALOG.map((p) => [p.id, p]));
const OPENCODE_MODEL_DEFAULT_EFFORTS: Record<string, AiEffortLevel> = {
  'opencode-go/deepseek-v4.1-flash': 'max',
  'opencode-go/glm-5.3-flash': 'max',
  'opencode-go/kimi-k3.2-flash': 'high'
};

function isCompatibleFrontendModel(provider: string, model: string): boolean {
  const m = model.trim().toLowerCase();
  if (!m) return provider === 'lms';
  if (provider === 'agy') {
    const base = m.replace(/-(low|medium|high|xhigh|max)$/, '');
    return base.startsWith('gemini-4-') || base === 'gemini-3.8-flash';
  }
  if (provider === 'gemini') return m.startsWith('gemini-2.5-');
  if (provider === 'opencode') {
    const base = m.split('#')[0];
    return (
      base === 'opencode-go/deepseek-v4.1-flash' ||
      base === 'opencode-go/glm-5.3-flash' ||
      base === 'opencode-go/kimi-k3.2-flash'
    );
  }
  if (provider === 'claude') return m === 'sonnet' || m === 'opus' || m === 'haiku' || m.startsWith('claude');
  if (provider === 'codex') return /^(gpt|o1|o3|o4)/.test(m) || m.includes('codex');
  if (provider === 'grok') return m.startsWith('grok');
  return true;
}

export function getVisibleProviders(
  currentProvider?: string,
  cliCache?: CliCache | null
): Array<AiProviderCatalogEntry & { available?: boolean }> {
  return AI_PROVIDER_CATALOG.filter((entry) => {
    const cached = cliCache?.clis?.[entry.id];
    const hidden = cached?.hidden ?? entry.hidden ?? false;
    return !hidden || currentProvider === entry.id;
  }).map((entry) => {
    const cached = cliCache?.clis?.[entry.id];
    return {
      ...entry,
      label: cached?.label || entry.label,
      available: cached?.available
    };
  });
}

export function getProviderModels(
  provider: string,
  cliCache?: CliCache | null,
  currentModel?: string
): AiModelOption[] {
  const entry = CATALOG_MAP.get(provider);
  const cachedModels = cliCache?.clis?.[provider]?.models || [];

  const toOption = (item: string | { id: string; label?: string; tier?: string }): AiModelOption => {
    if (typeof item === 'string') return { id: item, label: item };
    return {
      id: item.id,
      label: item.label || item.id,
      tier: item.tier as AiModelOption['tier']
    };
  };

  if (provider === 'lms') {
    const out: AiModelOption[] = [{ id: '', label: 'อัตโนมัติ (โมเดลที่โหลดใน LM Studio)', tier: 'local' }];
    for (const raw of cachedModels) {
      const opt = toOption(raw);
      if (opt.id && !out.some((o) => o.id === opt.id)) out.push(opt);
    }
    if (currentModel && !out.some((o) => o.id === currentModel)) {
      out.push({ id: currentModel, label: currentModel, tier: 'local' });
    }
    return out;
  }

  const base = entry ? [...entry.models] : cachedModels.map(toOption);
  if (provider === 'opencode') {
    return base;
  }
  if (
    currentModel &&
    isCompatibleFrontendModel(provider, currentModel) &&
    !base.some((o) => o.id === currentModel)
  ) {
    base.push({ id: currentModel, label: currentModel });
  }
  return base;
}

export function getDefaultModelForRole(
  provider: string,
  role: string,
  cliCache?: CliCache | null
): string {
  const entry = CATALOG_MAP.get(provider);
  const cached = cliCache?.clis?.[provider];
  const isHeavy = HEAVY_ROLES.has(role);
  if (isHeavy) {
    return cached?.heavyModel ?? entry?.heavyModel ?? '';
  }
  return cached?.defaultModel ?? entry?.defaultModel ?? '';
}

export function getProviderEfforts(
  provider: string,
  cliCache?: CliCache | null
): AiEffortLevel[] {
  const cached = cliCache?.clis?.[provider]?.efforts;
  if (Array.isArray(cached)) {
    return cached.filter((e): e is AiEffortLevel => e in EFFORT_LABELS);
  }
  return CATALOG_MAP.get(provider)?.efforts ?? [];
}

export function getDefaultEffortForModel(
  provider: string,
  model?: string,
  cliCache?: CliCache | null
): AiEffortLevel | undefined {
  if (provider !== 'opencode' || !model) return undefined;
  const efforts = getProviderEfforts(provider, cliCache);
  const base = model.trim().toLowerCase().split('#')[0];
  const modelDefault = OPENCODE_MODEL_DEFAULT_EFFORTS[base];
  return modelDefault && efforts.includes(modelDefault) ? modelDefault : undefined;
}

export function getDefaultEffortForProvider(
  provider: string,
  currentEffort?: string,
  cliCache?: CliCache | null,
  model?: string
): AiEffortLevel {
  const efforts = getProviderEfforts(provider, cliCache);
  if (efforts.length === 0) return 'medium';
  if (currentEffort && efforts.includes(currentEffort as AiEffortLevel)) {
    return currentEffort as AiEffortLevel;
  }
  const modelDefault = getDefaultEffortForModel(provider, model, cliCache);
  if (modelDefault) {
    return modelDefault;
  }
  const defaultEffort = (
    cliCache?.clis?.[provider]?.defaultEffort || CATALOG_MAP.get(provider)?.defaultEffort
  ) as AiEffortLevel | undefined;
  if (defaultEffort && efforts.includes(defaultEffort)) {
    return defaultEffort;
  }
  return efforts.includes('medium') ? 'medium' : efforts[0];
}
