import { describe, expect, it } from 'vitest';
import {
  getDefaultEffortForModel,
  getDefaultEffortForProvider,
  getDefaultModelForRole,
  getProviderEfforts,
  getProviderModels
} from './aiCatalog';
import type { CliCache } from './api';

describe('aiCatalog OpenCode effort options', () => {
  it('exposes only low, high, and max efforts for opencode', () => {
    expect(getProviderEfforts('opencode')).toEqual(['low', 'high', 'max']);
  });

  it('defaults opencode effort to max when unset or unsupported', () => {
    expect(getDefaultEffortForProvider('opencode')).toBe('max');
    expect(getDefaultEffortForProvider('opencode', 'medium')).toBe('max');
    expect(getDefaultEffortForProvider('opencode', 'xhigh')).toBe('max');
  });

  it('uses per-model default efforts for opencode without affecting explicit overrides', () => {
    expect(getDefaultEffortForModel('opencode', 'opencode-go/deepseek-v4.1-flash')).toBe('max');
    expect(getDefaultEffortForModel('opencode', 'opencode-go/glm-5.3-flash')).toBe('max');
    expect(getDefaultEffortForModel('opencode', 'opencode-go/kimi-k3.2-flash')).toBe('high');
    expect(getDefaultEffortForModel('claude', 'opus')).toBeUndefined();

    expect(
      getDefaultEffortForProvider('opencode', undefined, null, 'opencode-go/kimi-k3.2-flash')
    ).toBe('high');
    expect(
      getDefaultEffortForProvider('opencode', 'medium', null, 'opencode-go/kimi-k3.2-flash')
    ).toBe('high');
    expect(
      getDefaultEffortForProvider('opencode', 'xhigh', null, 'opencode-go/kimi-k3.2-flash')
    ).toBe('high');
    expect(
      getDefaultEffortForProvider('opencode', 'max', null, 'opencode-go/kimi-k3.2-flash')
    ).toBe('max');
    expect(
      getDefaultEffortForProvider('opencode', 'low', null, 'opencode-go/kimi-k3.2-flash')
    ).toBe('low');
    expect(
      getDefaultEffortForProvider('opencode', 'medium', null, 'opencode-go/deepseek-v4.1-flash')
    ).toBe('max');
  });

  it('preserves supported opencode efforts and honors cliCache defaultEffort', () => {
    expect(getDefaultEffortForProvider('opencode', 'low')).toBe('low');
    expect(getDefaultEffortForProvider('opencode', 'high')).toBe('high');
    expect(getDefaultEffortForProvider('opencode', 'max')).toBe('max');

    const cliCache: CliCache = {
      discoveredAt: 1,
      clis: {
        opencode: {
          name: 'opencode',
          label: 'OpenCode',
          type: 'cloud',
          available: true,
          executable: 'opencode-cli.exe',
          efforts: ['low', 'high', 'max'],
          defaultEffort: 'max',
          models: [
            { id: 'opencode-go/deepseek-v4.1-flash', label: 'DeepSeek V4.1 Flash' },
            { id: 'opencode-go/glm-5.3-flash', label: 'GLM 5.3 Flash' },
            { id: 'opencode-go/kimi-k3.2-flash', label: 'Kimi K3.2 Flash' }
          ]
        }
      }
    };

    expect(getProviderEfforts('opencode', cliCache)).toEqual(['low', 'high', 'max']);
    expect(getDefaultEffortForProvider('opencode', 'medium', cliCache)).toBe('max');
    expect(
      getDefaultEffortForProvider('opencode', 'medium', cliCache, 'opencode-go/kimi-k3.2-flash')
    ).toBe('high');
    expect(getProviderModels('opencode', cliCache).map((m) => m.id)).toEqual([
      'opencode-go/deepseek-v4.1-flash',
      'opencode-go/glm-5.3-flash',
      'opencode-go/kimi-k3.2-flash'
    ]);
  });
});

describe('aiCatalog agy and grok models', () => {
  it('matches active agy Gemini models without max effort and defaults to gemini-helium', () => {
    expect(getDefaultModelForRole('agy', 'assistant')).toBe('gemini-helium');
    expect(getDefaultModelForRole('agy', 'meetings')).toBe('gemini-4-neon');
    expect(getProviderEfforts('agy')).toEqual(['low', 'medium', 'high', 'xhigh']);
    expect(getProviderModels('agy').map((m) => m.id)).toEqual([
      'gemini-helium',
      'gemini-4-neon',
      'gemini-4-carbon',
      'gemini-4-hydrogen'
    ]);
    expect(getProviderModels('agy', null, 'gemini-4-argon').map((m) => m.id)).not.toContain(
      'gemini-4-argon'
    );
    expect(getProviderModels('agy', null, 'gemini-3.8-flash').map((m) => m.id)).not.toContain(
      'gemini-3.8-flash'
    );
  });

  it('keeps only grok-4.7 for grok and rejects grok-4.6', () => {
    expect(getProviderModels('grok').map((m) => m.id)).toEqual(['grok-4.7']);
    expect(getProviderModels('grok', null, 'grok-4.6').map((m) => m.id)).toEqual(['grok-4.7']);
  });
});
