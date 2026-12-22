<script lang="ts">
	import { titleWatchers, type Watcher } from '#lib/api/playback.ts';
	import Card from '#lib/components/Card.svelte';
	import { formatDateTime, formatPercent, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import { episodeCode } from '#lib/titles/status.ts';
	import { resolve } from '$app/paths';

	/**
	 * "Gesehen von" on the page of a title: every account of Jellyfin that watched the film or
	 * something of the series, the latest first, with how far it got.
	 */
	let { titleId, kind }: { titleId: number; kind: 'movie' | 'series' } = $props();

	let watchers = $state<Watcher[] | null>(null);
	let asked = 0;

	async function load(id: number): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await titleWatchers(id);
			if (ticket === asked) watchers = found;
		} catch {
			if (ticket === asked) watchers = [];
		}
	}

	$effect(() => {
		const id = titleId;
		watchers = null;
		void load(id);
		return reloadOnLive(() => void load(id), {
			sources: ['playback.sessions', 'playback.activity', 'playback.states']
		});
	});

	function describe(watcher: Watcher): string {
		if (watcher.watching) return t('playback.watchers.watching');
		if (kind === 'series') {
			const parts = [t('playback.watchers.episodes', { count: watcher.episodes_played })];
			if (watcher.last_season !== null && watcher.last_episode !== null) {
				parts.push(
					t('playback.watchers.lastEpisode', {
						episode: episodeCode(watcher.last_season, watcher.last_episode)
					})
				);
			}
			return parts.join(' · ');
		}
		if (watcher.completed) return t('playback.watchers.completed');
		return watcher.progress !== null
			? `${t('playback.watchers.started')} · ${t('playback.at', { percent: formatPercent(watcher.progress, i18n.locale) })}`
			: t('playback.watchers.started');
	}
</script>

<Card title={t('playback.watchers.title')}>
	{#snippet actions()}
		{#if watchers && watchers.length > 0}
			<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved, plus a query -->
			<a href={`${resolve('/playback')}?title=${titleId}`} class="link"
				>{t('playback.watchers.all')}</a
			>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
		{/if}
	{/snippet}
	{#if watchers === null}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if watchers.length === 0}
		<p class="text-sm text-fg-muted">{t('playback.watchers.none')}</p>
	{:else}
		<ul class="grid gap-3 text-sm">
			{#each watchers as watcher (watcher.user_id)}
				<li class="grid gap-0.5">
					<span class="flex flex-wrap items-baseline justify-between gap-x-3">
						<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved, plus a query -->
						<a
							href={`${resolve('/playback')}?user=${encodeURIComponent(watcher.user_id)}`}
							class="font-semibold hover:underline"
							title={t('playback.people.show', { name: watcher.name })}>{watcher.name}</a
						>
						<!-- eslint-enable svelte/no-navigation-without-resolve -->
						{#if watcher.last_at}
							<time
								class="text-xs text-fg-muted"
								datetime={watcher.last_at}
								title={formatDateTime(watcher.last_at, i18n.locale)}
								>{formatRelative(watcher.last_at, i18n.locale)}</time
							>
						{/if}
					</span>
					<span class={['text-xs', watcher.watching ? 'text-info' : 'text-fg-muted']}
						>{describe(watcher)}</span
					>
				</li>
			{/each}
		</ul>
	{/if}
</Card>
