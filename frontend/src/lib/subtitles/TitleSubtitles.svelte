<script lang="ts">
	import { getTitleGap, type TitleGap } from '#lib/api/subtitles.ts';
	import Card from '#lib/components/Card.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import GapBody from './GapBody.svelte';

	/**
	 * The card "Untertitel" of a title page (FP-16): what Bazarr misses for this film or series,
	 * with the same orders as the page "Untertitel". Nothing while nothing is missing.
	 */
	let {
		titleId,
		version = ''
	}: {
		titleId: number;
		/** Changes when the page learns something new about the subtitles: ask again. */
		version?: string;
	} = $props();

	let found = $state<TitleGap | null>(null);

	async function load(id: number): Promise<void> {
		try {
			found = await getTitleGap(id);
		} catch {
			// The page works without the card; the track still shows the step.
			found = null;
		}
	}

	$effect(() => {
		void version;
		void load(titleId);
	});
</script>

{#if found?.gap}
	<Card title={t('subtitles.card.title')} text={t('subtitles.card.text')}>
		{#snippet actions()}
			<a href={resolve('/subtitles')} class="link">{t('subtitles.card.all')}</a>
		{/snippet}
		<GapBody gap={found.gap} bazarr={found.bazarr} onchange={() => load(titleId)} />
	</Card>
{/if}
