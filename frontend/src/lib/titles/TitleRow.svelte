<script lang="ts">
	import { posterUrl, type Title } from '#lib/api/titles.ts';
	import Poster from '#lib/components/Poster.svelte';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import Progress from './Progress.svelte';
	import TitleBadge from './TitleBadge.svelte';
	import { kindLabel } from './status.ts';

	/** A title as a row of a list: small poster, name, state and since when. */
	let { title }: { title: Title } = $props();

	const meta = $derived([title.year, t(kindLabel[title.kind])].filter(Boolean).join(' · '));
</script>

<li>
	<a
		href={resolve('/titles/[id]', { id: String(title.id) })}
		class="flex min-w-0 items-center gap-3 px-3 py-2.5 hover:bg-surface-sunken"
	>
		<span class="w-10 shrink-0">
			<Poster src={posterUrl(title, 'small')} title={title.name} kind={title.kind} />
		</span>
		<span class="grid min-w-0 flex-1 gap-1">
			<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
				<span class="font-semibold [overflow-wrap:anywhere]">{title.name}</span>
				<span class="text-xs text-fg-muted">{meta}</span>
			</span>
			<span class="flex flex-wrap items-center gap-x-3 gap-y-1">
				<TitleBadge {title} />
				{#if title.episodes && title.episodes.episodes > 0}
					<span class="text-xs whitespace-nowrap text-fg-muted"
						>{t('titles.episodes', {
							files: title.episodes.files,
							episodes: title.episodes.episodes
						})}</span
					>
				{/if}
				<span class="text-xs text-fg-muted">
					{t('titles.changed')}
					<time
						datetime={title.status_changed_at}
						title={formatDateTime(title.status_changed_at, i18n.locale)}
						>{formatRelative(title.status_changed_at, i18n.locale)}</time
					>
				</span>
			</span>
			{#if title.progress !== null && title.status === 'downloading' && title.problem !== 'download_failed'}
				<span class="max-w-xs"><Progress value={title.progress} label={title.name} /></span>
			{/if}
		</span>
	</a>
</li>
