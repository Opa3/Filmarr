<script lang="ts">
	import type { UnwatchedTitle, WatchStats, WatchedTitle } from '#lib/api/stats.ts';
	import { formatDate } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import OutdatedHint from '#lib/playback/OutdatedHint.svelte';
	import BarList from './BarList.svelte';
	import StatTile from './StatTile.svelte';
	import { formatCount, type BarRow } from './figures.ts';
	import { resolve } from '$app/paths';

	// What was watched in Jellyfin, and what nobody ever started (FP-19.2). Numbers of accounts,
	// never their names: who watches what is private.
	let { numbers, now }: { numbers: WatchStats; now: number } = $props();

	const DAY = 86_400_000;
	const count = (value: number): string => formatCount(value, i18n.locale);
	const titleHref = (id: number): string => resolve('/titles/[id]', { id: String(id) });
	const named = (name: string, year: number | null): string => (year ? `${name} (${year})` : name);

	function watchedRows(entries: WatchedTitle[]): BarRow[] {
		return entries.map((entry) => ({
			key: String(entry.title_id),
			label: named(entry.name, entry.year),
			href: titleHref(entry.title_id),
			value: entry.plays,
			display: count(entry.plays),
			detail: t('stats.watching.detail', {
				people: count(entry.people),
				date: formatDate(entry.last_at, i18n.locale)
			})
		}));
	}

	function unwatchedRow(entry: UnwatchedTitle): BarRow {
		const since = entry.there_since ? Date.parse(entry.there_since) : null;
		return {
			key: String(entry.title_id),
			label: named(entry.name, entry.year),
			href: titleHref(entry.title_id),
			// The bar: how long it is there.
			value: since === null ? 0 : Math.max(0, (now - since) / DAY),
			display: entry.there_since
				? formatDate(entry.there_since, i18n.locale)
				: t('stats.watching.unknownSince'),
			detail: t(entry.kind === 'movie' ? 'stats.watching.movie' : 'stats.watching.show')
		};
	}

	const plays = $derived(numbers.movie_plays + numbers.episode_plays);
	const inLibrary = $derived(numbers.in_library.movie + numbers.in_library.series);
	const never = $derived(numbers.never.movie + numbers.never.series);
</script>

<section aria-labelledby="stats-watching" class="grid grid-cols-[minmax(0,1fr)] gap-4">
	<div>
		<h2 id="stats-watching" class="font-semibold">{t('stats.watching.title')}</h2>
		<p class="mt-0.5 text-sm text-fg-muted">{t('stats.watching.text')}</p>
	</div>
	<OutdatedHint outdated={numbers.outdated} readAt={numbers.watched_read_at} />
	<div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
		<StatTile
			label={t('stats.watching.plays')}
			value={count(plays)}
			hint={t('stats.watching.playsHint', {
				movies: count(numbers.movie_plays),
				episodes: count(numbers.episode_plays)
			})}
		/>
		<StatTile
			label={t('stats.watching.accounts')}
			value={count(numbers.accounts)}
			hint={t('stats.watching.accountsHint')}
		/>
		<StatTile
			label={t('stats.watching.completed')}
			value={count(numbers.completed)}
			hint={t('stats.watching.completedHint', { count: count(plays) })}
		/>
		<StatTile
			label={t('stats.watching.never')}
			value={count(never)}
			hint={t('stats.watching.neverHint', { count: count(inLibrary) })}
		/>
	</div>
	<div class="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-3">
		<figure class="grid gap-3 rounded-lg border border-border bg-surface-raised p-4">
			<figcaption class="text-sm font-semibold">{t('stats.watching.movies')}</figcaption>
			<BarList rows={watchedRows(numbers.movies)} empty={t('stats.watching.nothing')} />
		</figure>
		<figure class="grid gap-3 rounded-lg border border-border bg-surface-raised p-4">
			<figcaption class="grid gap-0.5">
				<span class="text-sm font-semibold">{t('stats.watching.series')}</span>
				<span class="text-xs text-fg-muted">{t('stats.watching.seriesNote')}</span>
			</figcaption>
			<BarList rows={watchedRows(numbers.series)} empty={t('stats.watching.nothing')} />
		</figure>
		<figure class="grid gap-3 rounded-lg border border-border bg-surface-raised p-4">
			<figcaption class="grid gap-0.5">
				<span class="text-sm font-semibold">{t('stats.watching.longest')}</span>
				<span class="text-xs text-fg-muted">{t('stats.watching.longestNote')}</span>
			</figcaption>
			<BarList
				rows={numbers.never_longest.map(unwatchedRow)}
				empty={inLibrary > 0 ? t('stats.watching.allWatched') : t('stats.watching.empty')}
			/>
		</figure>
	</div>
	<p class="text-xs text-fg-muted">
		{numbers.since
			? t('stats.watching.since', { date: formatDate(numbers.since, i18n.locale) })
			: t('stats.watching.nothingYet')}
	</p>
</section>
