import { describe, it, expect } from 'vitest';

import type { AdminProvider } from '../services/api';
import { describeProviderBadge, describeProvides, providersNeedRestart } from '../utils/providers';

const provider = (overrides: Partial<AdminProvider> = {}): AdminProvider => ({
  id: 'demo',
  name: 'Demo',
  version: '1.0.0',
  description: '',
  author: '',
  homepage: '',
  languages: [],
  provides: ['release_source'],
  state: 'disabled',
  error: null,
  enabled: false,
  restart_required: false,
  release_sources: [],
  metadata_providers: [],
  ...overrides,
});

describe('providers', () => {
  it('labels a provider by what is running now', () => {
    expect(describeProviderBadge(provider({ state: 'loaded', enabled: true }))).toEqual({
      label: 'On',
      tone: 'on',
    });
    expect(describeProviderBadge(provider())).toEqual({ label: 'Off', tone: 'off' });
    expect(describeProviderBadge(provider({ state: 'failed', enabled: true })).tone).toBe(
      'problem',
    );
    expect(describeProviderBadge(provider({ state: 'invalid' })).label).toBe('Invalid');
    expect(describeProviderBadge(provider({ state: 'fetch_failed' }))).toEqual({
      label: 'Download failed',
      tone: 'problem',
    });
  });

  it('says what happens at the next restart when a change is pending', () => {
    expect(describeProviderBadge(provider({ enabled: true, restart_required: true }))).toEqual({
      label: 'On after restart',
      tone: 'pending',
    });
    expect(describeProviderBadge(provider({ state: 'loaded', restart_required: true })).label).toBe(
      'Off after restart',
    );
  });

  it('asks for a restart when any provider needs one', () => {
    expect(providersNeedRestart([provider(), provider({ id: 'b', restart_required: true })])).toBe(
      true,
    );
    expect(providersNeedRestart([provider()])).toBe(false);
    expect(providersNeedRestart([])).toBe(false);
  });

  it('names what a provider provides', () => {
    expect(describeProvides(['release_source', 'metadata_provider'])).toBe(
      'Release source, Metadata provider',
    );
    expect(describeProvides(['something_new'])).toBe('something_new');
  });
});
