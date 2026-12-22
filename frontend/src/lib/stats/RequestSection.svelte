<script lang="ts">
	import type { PersonRequests, RequestStats } from '#lib/api/stats.ts';
	import { durationParts, formatDate } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { MessageKey } from '#lib/i18n/translate.ts';
	import BarList from './BarList.svelte';
	import StatTile from './StatTile.svelte';
	import { foldRows, formatCount, type BarRow } from './figures.ts';

	// Requests in Seerr per person, and how long until they were in Jellyfin (FP-19.2).
	let { numbers }: { numbers: RequestStats } = $props();

	/** People shown before the rest is folded into one row. */
	const ROWS = 8;
	const bands: MessageKey[] = [
		'stats.requests.band.0',
		'stats.requests.band.1',
		'stats.requests.band.2',
		'stats.requests.band.3',
		'stats.requests.band.4',
		'stats.requests.band.5'
	];

	const count = (value: number): string => formatCount(value, i18n.locale);
	function duration(seconds: number | null): string {
		if (seconds === null) return t('stats.requests.noValue');
		return durationParts(seconds)
			.map((part) => t(part.key, { count: part.count }))
			.join(' ');
	}

	function personDetail(available: number, declined: number, median: number | null): string {
		const parts = [t('stats.requests.personAvailable', { count: count(available) })];
		if (median !== null) {
			parts.push(t('stats.requests.personMedian', { duration: duration(median) }));
		}
		if (declined > 0) {
			parts.push(t('stats.requests.personDeclined', { count: count(declined) }));
		}
		return parts.join(' · ');
	}

	const people = $derived(
		foldRows(
			numbers.people.map((person): BarRow => ({
				key: person.name ?? '\u0000unnamed',
				label: person.name ?? t('stats.requests.unnamed'),
				value: person.requests,
				display: count(person.requests),
				detail: personDetail(person.available, person.declined, person.median_seconds)
			})),
			ROWS,
			(rest) => {
				const folded = numbers.people.slice(ROWS - 1);
				const sum = (pick: (person: PersonRequests) => number): number =>
					folded.reduce((total, person) => total + pick(person), 0);
				return {
					key: '\u0000others',
					label: t('stats.library.others', { count: rest.length }),
					value: sum((person) => person.requests),
					display: count(sum((person) => person.requests)),
					detail: personDetail(
						sum((person) => person.available),
						sum((person) => person.declined),
						null
					)
				};
			}
		)
	);
	const spread = $derived(
		numbers.measured === 0
			? []
			: numbers.spread.map((value, index): BarRow => ({
					key: String(index),
					label: t(bands[index] ?? 'stats.requests.band.5'),
					value,
					display: count(value)
				}))
	);
</script>

<section aria-labelledby="stats-requests" class="grid grid-cols-[minmax(0,1fr)] gap-4">
	<div>
		<h2 id="stats-requests" class="font-semibold">{t('stats.requests.title')}</h2>
		<p class="mt-0.5 text-sm text-fg-muted">{t('stats.requests.text')}</p>
	</div>
	<div class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
		<StatTile
			label={t('stats.requests.count')}
			value={count(numbers.requests)}
			hint={t('stats.requests.countHint', { count: count(numbers.declined) })}
		/>
		<StatTile
			label={t('stats.requests.available')}
			value={count(numbers.available)}
			hint={t('stats.requests.availableHint')}
		/>
		<StatTile
			label={t('stats.requests.open')}
			value={count(numbers.pending + numbers.underway)}
			hint={t('stats.requests.openHint', { count: count(numbers.pending) })}
		/>
		<StatTile
			label={t('stats.requests.median')}
			value={duration(numbers.median_seconds)}
			hint={t('stats.requests.medianHint', { count: count(numbers.measured) })}
		/>
		<StatTile
			label={t('stats.requests.slowest')}
			value={duration(numbers.slowest?.seconds ?? null)}
			hint={numbers.slowest?.name}
		/>
	</div>
	<div class="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-2">
		<figure class="grid gap-3 rounded-lg border border-border bg-surface-raised p-4">
			<figcaption class="text-sm font-semibold">{t('stats.requests.byPerson')}</figcaption>
			<BarList rows={people} empty={t('stats.requests.nobody')} />
		</figure>
		<figure class="grid gap-3 rounded-lg border border-border bg-surface-raised p-4">
			<figcaption class="grid gap-0.5">
				<span class="text-sm font-semibold">{t('stats.requests.spread')}</span>
				<span class="text-xs text-fg-muted">{t('stats.requests.spreadNote')}</span>
			</figcaption>
			<BarList rows={spread} empty={t('stats.requests.unmeasured')} />
		</figure>
	</div>
	<p class="text-xs text-fg-muted">
		{numbers.since
			? t('stats.requests.since', { date: formatDate(numbers.since, i18n.locale) })
			: t('stats.requests.nothingYet')}
	</p>
</section>
