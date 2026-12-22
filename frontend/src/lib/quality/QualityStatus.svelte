<script lang="ts">
	import { tick } from 'svelte';
	import { problemOf } from '#lib/api/problems.ts';
	import {
		applyQuality,
		getQualityStatus,
		planQualityApply,
		qualityCode,
		syncQuality,
		type QualityPlan,
		type QualityStatus
	} from '#lib/api/quality.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { serviceName } from '#lib/system/services.ts';
	import { resolve } from '$app/paths';
	import {
		changeLabel,
		moveRows,
		movedParts,
		profilesSentence,
		reasonLabel,
		serviceLabel,
		serviceState,
		serviceTone,
		stateLabel,
		stateTone
	} from './words.ts';

	/**
	 * Where the rules stand in the services (`GET /api/v1/quality`): the profile "Filmarr" in
	 * each, how many titles are on it, what Seerr gives a new title, and what the last write
	 * did. Two buttons: write the rules now, and put the existing titles onto the profile after
	 * a look at how many that are (docs/qualitaet.md).
	 */
	let {
		version = 0
	}: {
		/** Rises when the rules were saved on the page. */
		version?: number;
	} = $props();

	let status = $state<QualityStatus | null>(null);
	let problem = $state<string | null>(null);
	let busy = $state<'sync' | 'plan' | 'apply' | null>(null);
	let notice = $state<{ ok: boolean; text: string } | null>(null);
	/** The count of titles to move, while the person decides. */
	let plan = $state<QualityPlan | null>(null);
	/** The rules were saved and not written to the services since. */
	let unwritten = $state(false);
	let planPanel = $state<HTMLElement | null>(null);
	let planButton = $state<HTMLButtonElement | null>(null);

	/** The id of the profile "Filmarr" in a service; `null`: it is not there yet. */
	function profileOf(service: 'radarr' | 'sonarr'): number | null {
		return status?.services.find((check) => check.service === service)?.profile_id ?? null;
	}

	/** Whether the services have anything to move: at least one is connected. */
	const anyConnected = $derived(status?.services.some((check) => check.connected) ?? false);

	async function load(): Promise<void> {
		try {
			status = await getQualityStatus();
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
	}

	$effect(() => {
		if (version > 0) {
			unwritten = true;
			plan = null;
			notice = null;
		}
		void load();
	});

	/** What a refused or failed call says to the person. */
	function describe(cause: unknown): string {
		const code = qualityCode(cause);
		const message = problemOf(cause).message;
		if (code === 'disabled') return t('quality.error.disabled');
		if (code === 'busy') return t('quality.error.busy');
		if (code === 'unreachable') return t('quality.error.unreachable', { reason: message ?? '' });
		return message ?? t('error.network');
	}

	async function sync(): Promise<void> {
		if (busy) return;
		busy = 'sync';
		notice = null;
		plan = null;
		try {
			const report = await syncQuality();
			unwritten = false;
			if (report.outcomes.some((outcome) => outcome.state === 'failed')) {
				notice = { ok: false, text: t('quality.sync.failed') };
			} else if (report.outcomes.every((outcome) => outcome.state === 'skipped')) {
				notice = { ok: false, text: t('quality.sync.nothing') };
			} else {
				notice = { ok: true, text: t('quality.sync.done') };
			}
			await load();
		} catch (cause) {
			notice = { ok: false, text: describe(cause) };
			void load();
		} finally {
			busy = null;
		}
	}

	async function openPlan(): Promise<void> {
		if (busy) return;
		busy = 'plan';
		notice = null;
		try {
			plan = await planQualityApply();
			await tick();
			planPanel?.focus();
		} catch (cause) {
			notice = { ok: false, text: describe(cause) };
			void load();
		} finally {
			busy = null;
		}
	}

	/** Close the panel and give the focus back to the button that opened it. */
	async function closePlan(): Promise<void> {
		plan = null;
		await tick();
		planButton?.focus();
	}

	async function apply(): Promise<void> {
		if (busy) return;
		busy = 'apply';
		notice = null;
		try {
			const applied = await applyQuality();
			unwritten = false;
			plan = null;
			const failed = Object.values(applied.failed);
			const parts = movedParts(applied).map(
				(part) => `${serviceName[part.service]}: ${part.count}`
			);
			if (failed.length > 0) {
				const reason = failed.join('; ');
				notice = {
					ok: false,
					text:
						parts.length > 0
							? t('quality.apply.partly', { moved: parts.join(' · '), reason })
							: t('quality.apply.failed', { reason })
				};
			} else {
				notice = {
					ok: true,
					text:
						parts.length > 0
							? t('quality.apply.done', { moved: parts.join(' · ') })
							: t('quality.apply.none')
				};
			}
			await load();
		} catch (cause) {
			notice = { ok: false, text: describe(cause) };
			// A busy service keeps the panel; anything else changed the counts or the services.
			if (qualityCode(cause) !== 'busy') plan = null;
			void load();
		} finally {
			busy = null;
		}
	}
</script>

<Card id="state" title={t('quality.status.title')} text={t('quality.status.text')}>
	{#snippet actions()}
		{#if status?.last}
			<span class="text-fg-muted">
				{t('quality.last')}
				<time datetime={status.last.at} title={formatDateTime(status.last.at, i18n.locale)}
					>{formatRelative(status.last.at, i18n.locale)}</time
				>
			</span>
		{/if}
	{/snippet}

	{#if problem}
		<p class="text-sm text-danger" role="alert">{problem}</p>
	{/if}
	{#if status === null}
		{#if problem}
			<div>
				<button type="button" onclick={load} class={button.secondary}>{t('common.retry')}</button>
			</div>
		{:else}
			<p class="text-sm text-fg-muted">{t('common.loading')}</p>
		{/if}
	{:else}
		{#if !status.enabled}
			<p class="text-sm text-fg-muted">{t('quality.status.off')}</p>
		{:else if unwritten}
			<p class="text-sm text-fg-muted">{t('quality.status.unwritten')}</p>
		{/if}

		{#if status.enabled}
			<ul class="grid grid-cols-[minmax(0,1fr)] gap-3">
				{#each status.services as check (check.service)}
					{@const state = serviceState(check)}
					<li class="grid gap-1 text-sm">
						<div class="flex flex-wrap items-center gap-x-3 gap-y-1">
							<span class="font-medium">{serviceName[check.service]}</span>
							<StatusBadge label={t(serviceLabel(state))} tone={serviceTone[state]} />
						</div>
						{#if state === 'not_connected'}
							<p>
								<a href={resolve('/settings/connections')} class="link">{t('quality.connect')}</a>
							</p>
						{:else if check.error}
							<p class="[overflow-wrap:anywhere] text-danger">{check.error}</p>
						{:else if check.counts}
							<p class="text-fg-muted tabular-nums">
								{t('quality.titles', { on: check.counts.on_profile, total: check.counts.total })}
							</p>
							{#if check.counts.to_move > 0 && Object.keys(check.counts.by_profile).length > 0}
								<p class="[overflow-wrap:anywhere] text-fg-muted">
									{t('quality.elsewhere', {
										profiles: profilesSentence(check.counts.by_profile, t('quality.noProfile'))
									})}
								</p>
							{/if}
						{/if}
					</li>
				{/each}
			</ul>

			{#if status.seerr.length > 0 || status.seerr_error}
				<div class="grid gap-1 border-t border-border pt-3 text-sm">
					<h3 class="font-medium">Seerr</h3>
					{#each status.seerr as check (check.service)}
						{#if check.ok}
							<p class="text-fg-muted">
								{t('quality.seerr.ok', { service: serviceName[check.service] })}
							</p>
						{:else if profileOf(check.service) !== null}
							<p class="text-warn">
								{t('quality.seerr.other', {
									service: serviceName[check.service],
									server: check.server
								})}
							</p>
						{:else}
							<p class="text-fg-muted">
								{t('quality.seerr.later', { service: serviceName[check.service] })}
							</p>
						{/if}
					{/each}
					{#if status.seerr_error}
						<p class="[overflow-wrap:anywhere] text-fg-muted">
							{t('quality.seerr.error', { reason: status.seerr_error })}
						</p>
					{/if}
				</div>
			{/if}

			{#if status.last}
				<div class="grid gap-1 border-t border-border pt-3 text-sm">
					<h3 class="font-medium">{t('quality.last.title')}</h3>
					<ul class="grid grid-cols-[minmax(0,1fr)] gap-1.5">
						{#each status.last.outcomes as outcome (outcome.service)}
							{@const why = reasonLabel(outcome.reason)}
							<li class="flex flex-wrap items-center gap-x-2 gap-y-1">
								<span class="font-medium">{serviceName[outcome.service]}</span>
								<StatusBadge label={t(stateLabel(outcome.state))} tone={stateTone[outcome.state]} />
								{#if outcome.changed.length > 0}
									<span class="text-fg-muted">
										{outcome.changed.map((change) => t(changeLabel(change))).join(', ')}
									</span>
								{:else if why}
									<span class="text-fg-muted">{t(why)}</span>
								{/if}
								{#if outcome.error}
									<span class="[overflow-wrap:anywhere] text-danger">{outcome.error}</span>
								{/if}
							</li>
						{/each}
					</ul>
				</div>
			{/if}
		{/if}

		<div class="flex flex-wrap items-center gap-2 border-t border-border pt-4">
			<button
				type="button"
				onclick={sync}
				disabled={!status.enabled || busy !== null}
				title={t('quality.sync.hint')}
				class={button.secondary}
			>
				{busy === 'sync' ? t('quality.syncing') : t('quality.sync')}
			</button>
			<button
				type="button"
				bind:this={planButton}
				onclick={openPlan}
				disabled={!status.enabled || busy !== null || plan !== null}
				title={t('quality.apply.hint')}
				class={button.secondary}
			>
				{busy === 'plan' ? t('common.loading') : t('quality.apply')}
			</button>
			<p class="text-sm" aria-live="polite">
				{#if notice}
					<span class={notice.ok ? 'text-ok' : 'text-danger'}>{notice.text}</span>
				{/if}
			</p>
		</div>

		{#if plan}
			{@const rows = moveRows(plan)}
			<div
				bind:this={planPanel}
				tabindex="-1"
				class="grid gap-3 rounded-md border border-border bg-surface-sunken px-4 py-3 text-sm"
				role="group"
				aria-label={t('quality.apply')}
			>
				{#if rows.length === 0}
					<p role="status">
						{anyConnected ? t('quality.apply.nothing') : t('quality.apply.noService')}
					</p>
					<div>
						<button type="button" onclick={closePlan} class={button.quiet}>
							{t('quality.close')}
						</button>
					</div>
				{:else}
					<p role="status">{t('quality.apply.intro')}</p>
					<ul class="grid gap-0.5 tabular-nums">
						{#each rows as row (row.service)}
							<li>
								{t('quality.apply.row', {
									service: serviceName[row.service],
									count: row.count,
									total: row.total
								})}
							</li>
						{/each}
					</ul>
					<p class="text-fg-muted">{t('quality.apply.keeps')}</p>
					<p class="text-fg-muted">{t('quality.apply.slow')}</p>
					<div class="flex flex-wrap gap-2">
						<button type="button" onclick={apply} disabled={busy !== null} class={button.primary}>
							{busy === 'apply' ? t('quality.applying') : t('quality.apply.go')}
						</button>
						<button type="button" onclick={closePlan} disabled={busy !== null} class={button.quiet}>
							{t('quality.cancel')}
						</button>
					</div>
				{/if}
			</div>
		{/if}
	{/if}
</Card>
