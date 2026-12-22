<script lang="ts">
	import type { Connection } from '#lib/api/connections.ts';
	import Card from '#lib/components/Card.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { toneDot, toneText } from '#lib/components/tone.ts';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import { isFailing, stateView } from './kinds.ts';

	/**
	 * The state of the services at a glance: on the overview one line of tags (name, version,
	 * and the state if it is not "verbunden"), on the system page a row per service with the last
	 * check and the last error.
	 */
	let {
		connections,
		detailed = false
	}: {
		/** In the order of the kinds, as the API returns them. */
		connections: readonly Connection[];
		detailed?: boolean;
	} = $props();
</script>

<Card id="services" title={t('connections.summary.title')} text={t('connections.summary.text')}>
	{#snippet actions()}
		<a href={resolve('/settings/connections')} class="link">{t('connections.summary.manage')}</a>
	{/snippet}

	{#if connections.length === 0}
		<p class="text-sm text-fg-muted">{t('connections.summary.empty')}</p>
	{:else if !detailed}
		<ul class="flex flex-wrap gap-2">
			{#each connections as connection (connection.id)}
				{@const view = stateView(connection)}
				{@const fine = connection.enabled && connection.state === 'ok'}
				<li
					class="inline-flex max-w-full min-w-0 items-center gap-2 rounded-md border border-border px-2.5 py-1.5 text-sm"
				>
					<span class={['size-2 shrink-0 rounded-full', toneDot[view.tone]]} aria-hidden="true"
					></span>
					<span class="truncate font-medium">{connection.name}</span>
					{#if fine}
						<span class="sr-only">{t(view.label)}</span>
						{#if connection.version}
							<span class="truncate text-fg-muted">{connection.version}</span>
						{/if}
					{:else}
						<span class={['whitespace-nowrap', toneText[view.tone]]}>{t(view.label)}</span>
					{/if}
				</li>
			{/each}
		</ul>
	{:else}
		<ul class="grid grid-cols-[minmax(0,1fr)] divide-y divide-border">
			{#each connections as connection (connection.id)}
				{@const view = stateView(connection)}
				<li
					class="grid grid-cols-[minmax(0,1fr)] gap-x-4 gap-y-1 py-2.5 text-sm first:pt-0 last:pb-0 sm:grid-cols-[minmax(0,9rem)_10rem_minmax(0,1fr)] sm:items-baseline"
				>
					<span class="font-medium [overflow-wrap:anywhere]">{connection.name}</span>
					<span><StatusBadge label={t(view.label)} tone={view.tone} /></span>
					<span class="[overflow-wrap:anywhere] text-fg-muted">
						{#if connection.version}
							<span class="font-medium text-fg">{connection.version}</span> ·
						{/if}
						{#if connection.checked_at}
							{t('connections.checked')}
							<time
								datetime={connection.checked_at}
								title={formatDateTime(connection.checked_at, i18n.locale)}
								>{formatRelative(connection.checked_at, i18n.locale)}</time
							>
						{:else}
							{t('connections.notChecked')}
						{/if}
					</span>
					{#if isFailing(connection) && connection.last_error}
						<span class="[overflow-wrap:anywhere] text-danger sm:col-span-3"
							>{connection.last_error}</span
						>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}
</Card>
