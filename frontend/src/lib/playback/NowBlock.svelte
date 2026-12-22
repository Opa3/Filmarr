<script lang="ts">
	import { nowPlaying, type Playback } from '#lib/api/playback.ts';
	import Card from '#lib/components/Card.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import { resolve } from '$app/paths';
	import PlaybackRow from './PlaybackRow.svelte';

	/**
	 * "Läuft gerade": who watches what right now, on the overview and above the history. Each
	 * look of Filmarr at the sessions of Jellyfin (every 30 seconds) and at its activity log
	 * refreshes it. Nothing is shown while nothing runs.
	 */
	let { withLink = true }: { withLink?: boolean } = $props();

	let items = $state<Playback[]>([]);
	let asked = 0;

	async function load(): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await nowPlaying();
			if (ticket === asked) items = found;
		} catch {
			// The page works without it.
		}
	}

	$effect(() => {
		void load();
		return reloadOnLive(() => void load(), {
			sources: ['playback.sessions', 'playback.activity']
		});
	});
</script>

{#if items.length > 0}
	<Card title={t('playback.now.title')} flush>
		{#snippet actions()}
			{#if withLink}
				<a href={resolve('/playback')} class="link">{t('playback.now.all')}</a>
			{/if}
		{/snippet}
		<RowList label={t('playback.now.title')}>
			{#each items as playback (playback.id)}
				<PlaybackRow {playback} live />
			{/each}
		</RowList>
	</Card>
{/if}
