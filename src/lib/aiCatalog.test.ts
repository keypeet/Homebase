import { describe, expect, it } from 'vitest';
import {
  getDefaultEffortForProvider,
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
          executable: 'opencode.cmd',
          efforts: ['low', 'high', 'max'],
          defaultEffort: 'max',
          models: [
            { id: 'opencode-go/deepseek-v4.1-flash', label: 'DeepSeek V4.1 Flash' },
            { id: 'opencode-go/glm-5.3-flash', label: 'GLM 5.3 Flash' }
          ]
        }
      }
    };

    expect(getProviderEfforts('opencode', cliCache)).toEqual(['low', 'high', 'max']);
    expect(getDefaultEffortForProvider('opencode', 'medium', cliCache)).toBe('max');
    expect(getProviderModels('opencode', cliCache)).toHaveLength(2);
  });
});
