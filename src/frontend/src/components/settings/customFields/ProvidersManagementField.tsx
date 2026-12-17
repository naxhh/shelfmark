import { useState } from 'react';

import { useMountEffect } from '../../../hooks/useMountEffect';
import type { AdminProvider } from '../../../services/api';
import { getAdminProviders, setAdminProviderEnabled } from '../../../services/api';
import type { ProviderTone } from '../../../utils/providers';
import {
  describeProviderBadge,
  describeProvides,
  providersNeedRestart,
} from '../../../utils/providers';
import { ToggleSwitch } from '../../shared';
import type { CustomSettingsFieldRendererProps } from './types';

const BADGE_CLASSES: Record<ProviderTone, string> = {
  on: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300',
  off: 'bg-gray-500/15 opacity-70',
  problem: 'bg-red-500/15 text-red-700 dark:text-red-300',
  pending: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
};

const PROBLEM_STATES = new Set<AdminProvider['state']>(['invalid', 'fetch_failed']);

const toMessage = (err: unknown, fallback: string): string =>
  err instanceof Error ? err.message : fallback;

interface ProviderCardProps {
  provider: AdminProvider;
  busy: boolean;
  confirming: boolean;
  onToggle: (provider: AdminProvider, enabled: boolean) => void;
  onConfirm: (provider: AdminProvider) => void;
  onCancel: () => void;
}

const ProviderCard = ({
  provider,
  busy,
  confirming,
  onToggle,
  onConfirm,
  onCancel,
}: ProviderCardProps) => {
  const badge = describeProviderBadge(provider);
  const meta = [
    describeProvides(provider.provides),
    provider.version && `v${provider.version}`,
    provider.author,
    provider.languages.join(', '),
  ].filter(Boolean);

  return (
    <div className="rounded-lg border border-(--border-muted) p-3">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{provider.name}</span>
            <span className={`rounded-full px-2 py-0.5 text-xs ${BADGE_CLASSES[badge.tone]}`}>
              {badge.label}
            </span>
          </div>
          {meta.length > 0 && <p className="text-xs opacity-60">{meta.join(' · ')}</p>}
        </div>
        <ToggleSwitch
          checked={provider.enabled}
          disabled={busy || confirming || (!provider.enabled && PROBLEM_STATES.has(provider.state))}
          onChange={(enabled) => onToggle(provider, enabled)}
          ariaLabel={`Turn ${provider.name} ${provider.enabled ? 'off' : 'on'}`}
        />
      </div>
      {provider.description && <p className="mt-2 text-sm opacity-80">{provider.description}</p>}
      {provider.error && (
        <p className="mt-2 text-xs break-words text-red-700 dark:text-red-300">{provider.error}</p>
      )}
      {confirming && (
        <div className="mt-3 rounded-lg bg-amber-500/15 px-3 py-2 text-sm text-amber-700 dark:text-amber-300">
          <p>
            A provider is code that runs inside Shelfmark with its permissions. It can read your
            settings, API keys and users database and reach your network. Shelfmark does not review
            it. Only turn on providers you trust.
          </p>
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              className="rounded-md bg-amber-600 px-3 py-1 text-white"
              onClick={() => onConfirm(provider)}
            >
              Turn on
            </button>
            <button type="button" className="rounded-md px-3 py-1" onClick={onCancel}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export const ProvidersManagementField = ({ onShowToast }: CustomSettingsFieldRendererProps) => {
  const [providers, setProviders] = useState<AdminProvider[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [confirmId, setConfirmId] = useState<string | null>(null);

  useMountEffect(() => {
    void getAdminProviders()
      .then(setProviders)
      .catch((err: unknown) => {
        setLoadError(toMessage(err, 'Failed to load providers'));
      });
  });

  const apply = async (provider: AdminProvider, enabled: boolean) => {
    setConfirmId(null);
    setBusyId(provider.id);
    try {
      setProviders(await setAdminProviderEnabled(provider.id, enabled));
    } catch (err) {
      onShowToast?.(toMessage(err, 'Could not change the provider'), 'error');
    } finally {
      setBusyId(null);
    }
  };

  const handleToggle = (provider: AdminProvider, enabled: boolean) => {
    if (enabled) {
      setConfirmId(provider.id);
      return;
    }
    void apply(provider, false);
  };

  if (loadError) {
    return <p className="text-sm text-red-700 dark:text-red-300">{loadError}</p>;
  }
  if (providers === null) {
    return <p className="text-sm opacity-60">Loading providers...</p>;
  }
  if (providers.length === 0) {
    return (
      <p className="text-sm opacity-60">
        No providers found. Put a provider folder in the providers folder of your config directory
        and restart Shelfmark.
      </p>
    );
  }

  return (
    <div className="space-y-3">
      {providersNeedRestart(providers) && (
        <div className="rounded-lg bg-amber-500/15 px-3 py-2 text-sm text-amber-700 dark:text-amber-300">
          Restart Shelfmark to apply these changes.
        </div>
      )}
      {providers.map((provider) => (
        <ProviderCard
          key={provider.id}
          provider={provider}
          busy={busyId === provider.id}
          confirming={confirmId === provider.id}
          onToggle={handleToggle}
          onConfirm={(target) => void apply(target, true)}
          onCancel={() => setConfirmId(null)}
        />
      ))}
    </div>
  );
};
