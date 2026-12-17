import type { AdminProvider } from '../services/api';

export type ProviderTone = 'on' | 'off' | 'problem' | 'pending';

export interface ProviderBadge {
  label: string;
  tone: ProviderTone;
}

const PROVIDES_LABELS: Record<string, string> = {
  release_source: 'Release source',
  metadata_provider: 'Metadata provider',
};

const STATE_BADGES: Record<AdminProvider['state'], ProviderBadge> = {
  loaded: { label: 'On', tone: 'on' },
  failed: { label: 'Failed to load', tone: 'problem' },
  invalid: { label: 'Invalid', tone: 'problem' },
  fetch_failed: { label: 'Download failed', tone: 'problem' },
  disabled: { label: 'Off', tone: 'off' },
};

export const describeProviderBadge = (provider: AdminProvider): ProviderBadge => {
  if (provider.restart_required) {
    return {
      label: provider.enabled ? 'On after restart' : 'Off after restart',
      tone: 'pending',
    };
  }
  return STATE_BADGES[provider.state];
};

export const describeProvides = (provides: string[]): string =>
  provides.map((kind) => PROVIDES_LABELS[kind] ?? kind).join(', ');

export const providersNeedRestart = (providers: AdminProvider[]): boolean =>
  providers.some((provider) => provider.restart_required);
