<script lang="ts">
	import {
		findCandidates,
		pickCandidate,
		subtitleFailureOf,
		type Candidate,
		type HitTarget,
		type Picked
	} from '#lib/api/subtitles.ts';
	import { button } from '#lib/components/classes.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { languageText, scorePercent, subtitleFailureText } from './words.ts';

	/**
	 * What the subtitle providers have for a film or an episode, best fitting first; one of them
	 * is loaded by its button. Asking the providers takes a while, Bazarr waits for all of them.
	 */
	let {
		target,
		onpicked
	}: {
		target: HitTarget;
		onpicked: (picked: Picked) => void;
	} = $props();

	let hits = $state<Candidate[] | null>(null);
	let problem = $state<Text | null>(null);
	let busy = $state<string | null>(null);
	let loaded = $state<Text | null>(null);

	const variants = $derived({
		forced: t('subtitles.variant.forced'),
		hi: t('subtitles.variant.hi')
	});

	async function find(current: HitTarget): Promise<void> {
		hits = null;
		problem = null;
		loaded = null;
		try {
			const found = await findCandidates(current);
			hits = [...found].sort((a, b) => b.score - a.score);
		} catch (error) {
			problem = subtitleFailureText(subtitleFailureOf(error));
		}
	}

	// Primitives, so a new object for the same film or episode does not ask the providers again.
	const kind = $derived(target.kind);
	const id = $derived(target.id);

	$effect(() => {
		void find({ kind, id });
	});

	async function take(hit: Candidate): Promise<void> {
		busy = hit.id;
		problem = null;
		try {
			const picked = await pickCandidate({ kind, id }, hit.id);
			loaded = {
				key: 'subtitles.hits.loaded',
				params: {
					language: languageText(picked.language, i18n.locale, variants),
					provider: picked.provider
				}
			};
			onpicked(picked);
		} catch (error) {
			problem = subtitleFailureText(subtitleFailureOf(error));
		} finally {
			busy = null;
		}
	}
</script>

<div class="grid min-w-0 gap-3">
	<h3 class="text-sm font-semibold">{t('subtitles.hits.title')}</h3>
	{#if problem}
		<p class="text-sm text-danger" role="alert">{t(problem.key, problem.params)}</p>
	{/if}
	{#if loaded}
		<p class="text-sm text-ok" role="status">{t(loaded.key, loaded.params)}</p>
	{:else if hits === null && !problem}
		<p class="text-sm text-fg-muted" role="status">{t('subtitles.hits.searching')}</p>
	{:else if hits !== null && hits.length === 0}
		<p class="text-sm text-fg-muted">{t('subtitles.hits.none')}</p>
	{:else if hits !== null}
		<ul class="grid divide-y divide-border rounded-md border border-border bg-surface">
			{#each hits as hit (hit.id)}
				<li class="flex min-w-0 flex-wrap items-start gap-x-3 gap-y-2 px-3 py-2.5">
					<div class="grid min-w-0 flex-[1_1_16rem] gap-0.5 text-sm">
						<span class="font-medium">
							{languageText(hit.language, i18n.locale, variants)} · {hit.provider}
							<span class="text-xs font-normal text-fg-muted"
								>{t('subtitles.hits.score', { score: scorePercent(hit.score) })}</span
							>
						</span>
						{#if hit.release_names.length > 0}
							<span class="text-xs [overflow-wrap:anywhere] text-fg-muted"
								>{hit.release_names.join(', ')}</span
							>
						{/if}
						{#if hit.uploader || hit.misses.length > 0}
							<span class="flex flex-wrap gap-x-3 text-xs text-fg-muted">
								{#if hit.uploader}<span>{t('subtitles.hits.uploader', { name: hit.uploader })}</span
									>{/if}
								{#if hit.misses.length > 0}
									<span>{t('subtitles.hits.misses', { list: hit.misses.join(', ') })}</span>
								{/if}
							</span>
						{/if}
					</div>
					<button
						type="button"
						class={[button.smallSecondary, 'ml-auto']}
						disabled={busy !== null}
						onclick={() => take(hit)}
						>{busy === hit.id ? t('common.loading') : t('subtitles.hits.take')}</button
					>
				</li>
			{/each}
		</ul>
	{/if}
</div>
