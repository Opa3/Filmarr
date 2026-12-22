<script lang="ts">
	import {
		getBazarrState,
		resetProviders,
		subtitleFailureOf,
		type BazarrJobState,
		type BazarrState
	} from '#lib/api/subtitles.ts';
	import Card from '#lib/components/Card.svelte';
	import { access } from '#lib/auth/access.svelte.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { button } from '#lib/components/classes.ts';
	import type { Tone } from '#lib/components/tone.ts';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { subtitleFailureText } from './words.ts';

	/**
	 * Bazarr itself, asked live: which providers deliver and which are blocked (and until when),
	 * and what is in its queue. The blocks can be lifted here.
	 */
	let {
		version = 0
	}: {
		/** Raised after an order of the page or by its button, so Bazarr is asked again. */
		version?: number;
	} = $props();

	let known = $state<BazarrState | null>(null);
	let problem = $state<Text | null>(null);
	let resetting = $state(false);
	let resetNote = $state<Text | null>(null);

	async function load(): Promise<void> {
		try {
			known = await getBazarrState();
			problem = null;
		} catch (error) {
			problem = subtitleFailureText(subtitleFailureOf(error));
		}
	}

	$effect(() => {
		void version;
		void load();
	});

	async function reset(): Promise<void> {
		resetting = true;
		resetNote = null;
		try {
			const { reset } = await resetProviders();
			resetNote =
				reset.length > 0
					? { key: 'subtitles.providers.reset.done', params: { list: reset.join(', ') } }
					: { key: 'subtitles.providers.reset.nothing' };
			await load();
		} catch (error) {
			resetNote = subtitleFailureText(subtitleFailureOf(error));
		} finally {
			resetting = false;
		}
	}

	const jobTones: Record<BazarrJobState, Tone> = {
		pending: 'muted',
		running: 'busy',
		failed: 'danger',
		completed: 'ok',
		unknown: 'muted'
	};
	const blocked = $derived(known?.providers.filter((provider) => !provider.ok).length ?? 0);
</script>

<div class="grid min-w-0 content-start gap-5">
	<Card title={t('subtitles.providers.title')} text={t('subtitles.providers.text')} flush>
		<div class="grid min-w-0 gap-3 px-4 py-3">
			{#if problem}
				<p class="text-sm text-danger" role="alert">{t(problem.key, problem.params)}</p>
			{:else if known === null}
				<p class="text-sm text-fg-muted">{t('common.loading')}</p>
			{:else if known.providers.length === 0}
				<p class="text-sm text-fg-muted">{t('subtitles.providers.none')}</p>
			{:else}
				<ul class="grid gap-2 text-sm">
					{#each known.providers as provider (provider.name)}
						<li class="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-1">
							<span class="min-w-0 truncate font-medium">{provider.name}</span>
							<span class="flex items-center gap-2">
								{#if !provider.ok && provider.blocked_until}
									<time
										class="text-xs text-fg-muted"
										datetime={provider.blocked_until}
										title={provider.reason ?? undefined}
										>{t('subtitles.providers.until', {
											time: formatDateTime(provider.blocked_until, i18n.locale)
										})}</time
									>
								{/if}
								<StatusBadge
									label={provider.ok
										? t('subtitles.providers.ok')
										: t('subtitles.providers.blocked')}
									tone={provider.ok ? 'ok' : 'warn'}
								/>
							</span>
						</li>
					{/each}
				</ul>
			{/if}
			{#if resetNote}
				<p class="text-sm text-fg-muted" role="status">{t(resetNote.key, resetNote.params)}</p>
			{/if}
			{#if known && known.providers.length > 0 && !access.readOnly}
				<div class="grid justify-items-start gap-1.5">
					<button
						type="button"
						class={button.smallSecondary}
						disabled={resetting || blocked === 0}
						onclick={reset}
						>{resetting ? t('common.loading') : t('subtitles.providers.reset')}</button
					>
					<p class="text-xs text-fg-muted">{t('subtitles.providers.reset.hint')}</p>
				</div>
			{/if}
		</div>
	</Card>

	<Card title={t('subtitles.jobs.title')} text={t('subtitles.jobs.text')} flush>
		<div class="min-w-0 px-4 py-3">
			{#if problem}
				<p class="text-sm text-fg-muted">{t(problem.key, problem.params)}</p>
			{:else if known === null}
				<p class="text-sm text-fg-muted">{t('common.loading')}</p>
			{:else if known.jobs.length === 0}
				<p class="text-sm text-fg-muted">{t('subtitles.jobs.none')}</p>
			{:else}
				<ul class="grid gap-2.5 text-sm">
					{#each known.jobs as job (job.id)}
						<li class="grid min-w-0 gap-0.5">
							<span class="flex min-w-0 items-start justify-between gap-3">
								<span class="min-w-0 [overflow-wrap:anywhere]">{job.name}</span>
								<StatusBadge
									label={t(`subtitles.jobs.state.${job.state}`)}
									tone={jobTones[job.state]}
								/>
							</span>
							<span class="flex flex-wrap gap-x-3 text-xs text-fg-muted">
								{#if job.updated_at}
									<time
										datetime={job.updated_at}
										title={formatDateTime(job.updated_at, i18n.locale)}
										>{formatRelative(job.updated_at, i18n.locale)}</time
									>
								{/if}
								{#if job.message}<span class="[overflow-wrap:anywhere]">{job.message}</span>{/if}
							</span>
						</li>
					{/each}
				</ul>
			{/if}
		</div>
	</Card>
</div>
