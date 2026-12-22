<script lang="ts">
	import type { Connection, ConnectionKindInfo } from '#lib/api/connections.ts';
	import {
		getHermesStatus,
		type HermesReportSettings,
		type HermesSettings,
		type HermesStatus
	} from '#lib/api/hermes.ts';
	import { getSection } from '#lib/api/settings.ts';
	import Card from '#lib/components/Card.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { stateView } from '#lib/connections/kinds.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import { onMount } from 'svelte';
	import { setupSteps, stepSearch, type SetupStepId } from './steps.ts';

	/** What is set up now: each service with its state, and Hermes. Each row leads to its step. */
	let {
		kinds,
		connections
	}: {
		kinds: readonly ConnectionKindInfo[];
		connections: readonly Connection[];
	} = $props();

	let hermes = $state<{
		settings: HermesSettings;
		reports: HermesReportSettings;
		status: HermesStatus;
	} | null>(null);

	onMount(() => {
		void Promise.all([
			getSection<HermesSettings>('hermes'),
			getSection<HermesReportSettings>('hermes_reports'),
			getHermesStatus()
		])
			.then(([settings, reports, status]) => (hermes = { settings, reports, status }))
			.catch(() => {
				// Without an answer the Hermes part stays away; the services are what counts.
			});
	});

	/** The step that sets up a kind of service. */
	function stepOf(kind: string): SetupStepId {
		return setupSteps.find((step) => step.kinds?.some((item) => item === kind))?.id ?? 'welcome';
	}

	const byKind = $derived(new Map(connections.map((connection) => [connection.kind, connection])));
	const ordered = $derived(
		setupSteps.flatMap((step) =>
			(step.kinds ?? []).flatMap((kind) => kinds.filter((info) => info.kind === kind))
		)
	);
</script>

{#snippet change(step: SetupStepId)}
	<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query -->
	<a href={`${resolve('/setup')}${stepSearch(step)}`} class="text-sm link">
		{t('setup.done.change')}
	</a>
{/snippet}

<Card title={t('setup.done.services')} flush>
	<ul class="divide-y divide-border">
		{#each ordered as info (info.kind)}
			{@const connection = byKind.get(info.kind)}
			<li class="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
				<span class="min-w-0 flex-1 truncate font-medium">{connection?.name ?? info.label}</span>
				{#if connection}
					{@const view = stateView(connection)}
					{#if connection.version}
						<span class="text-sm text-fg-muted">{connection.version}</span>
					{/if}
					<StatusBadge label={t(view.label)} tone={view.tone} />
				{:else}
					<StatusBadge label={t('setup.done.notSet')} tone="muted" />
				{/if}
				{@render change(stepOf(info.kind))}
			</li>
		{/each}
	</ul>
</Card>

{#if hermes}
	<Card title={t('setup.done.hermes')} flush>
		<ul class="divide-y divide-border">
			<li class="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
				<span class="min-w-0 flex-1 font-medium">{t('setup.done.tools')}</span>
				<StatusBadge
					label={hermes.settings.enabled ? t('setup.done.on') : t('setup.done.off')}
					tone={hermes.settings.enabled ? 'ok' : 'muted'}
				/>
				{@render change('hermes')}
			</li>
			<li class="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
				<span class="min-w-0 flex-1 font-medium">{t('setup.done.token')}</span>
				<StatusBadge
					label={hermes.status.token_set ? t('setup.done.tokenSet') : t('setup.done.tokenMissing')}
					tone={hermes.status.token_set ? 'ok' : 'muted'}
				/>
				{@render change('hermes')}
			</li>
			<li class="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
				<span class="min-w-0 flex-1 font-medium">{t('setup.done.reports')}</span>
				<StatusBadge
					label={hermes.reports.enabled ? t('setup.done.on') : t('setup.done.off')}
					tone={hermes.reports.enabled ? 'ok' : 'muted'}
				/>
				{@render change('reports')}
			</li>
		</ul>
	</Card>
{/if}

<p class="text-sm text-fg-muted">{t('setup.done.again')}</p>
