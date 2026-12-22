<script lang="ts">
	import type { ColumnName, DashboardItem } from '#lib/api/dashboard.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import Progress from '#lib/titles/Progress.svelte';
	import { resolve } from '$app/paths';
	import { BookOpen, ExternalLink, Film, Tv } from '@lucide/svelte';
	import { appName, itemLink, kindLabel, kindTone } from './kinds.ts';

	/**
	 * One line of a column of the Gesamtübersicht: what it is, a sentence about it, how far it
	 * has come, which app it belongs to and since when. A click leads to it in its own app.
	 */
	let { item, column }: { item: DashboardItem; column: ColumnName } = $props();

	// What `resolve` puts before a route: the folder Filmarr is served from.
	const base = resolve('/').replace(/\/$/, '');
	const link = $derived(itemLink(item, base));
	const Icon = $derived(item.media === 'book' ? BookOpen : item.media === 'movie' ? Film : Tv);
	const mediaWord = $derived(item.media ? t(`dashboard.media.${item.media}`) : null);
	const app = $derived(appName(item.app));
</script>

<li class="flex min-w-0 gap-3 px-4 py-3">
	<span class="mt-0.5 shrink-0 text-fg-faint" title={mediaWord ?? undefined}>
		{#if item.media}
			<Icon class="size-4" aria-hidden="true" />
			<span class="sr-only">{mediaWord}</span>
		{:else}
			<span class="block size-4"></span>
		{/if}
	</span>
	<div class="grid min-w-0 flex-1 gap-1">
		<div class="flex min-w-0 items-baseline gap-2">
			<!-- eslint-disable svelte/no-navigation-without-resolve -- the app and the path come with the item -->
			<a
				href={link}
				class="inline-flex min-w-0 items-center gap-1 font-semibold hover:underline"
				target={item.external ? '_blank' : undefined}
				rel={item.external ? 'noopener noreferrer' : undefined}
				title={item.external ? t('dashboard.opensIn', { app }) : undefined}
			>
				<span class="truncate">{item.title}</span>
				{#if item.external}
					<ExternalLink class="size-3 shrink-0 text-fg-faint" aria-hidden="true" />
					<span class="sr-only">{t('dashboard.opensIn', { app })}</span>
				{/if}
			</a>
			<!-- eslint-enable svelte/no-navigation-without-resolve -->
			{#if item.subtitle}
				<span class="truncate text-xs whitespace-nowrap text-fg-muted">{item.subtitle}</span>
			{/if}
		</div>
		{#if item.text}
			<p class="text-sm [overflow-wrap:anywhere] text-fg-muted">{item.text}</p>
		{/if}
		{#if item.progress !== null}
			<Progress value={item.progress} tone="busy" label={item.title} />
		{/if}
		<div class="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-fg-muted">
			{#if column !== 'recent'}
				<StatusBadge label={kindLabel(item.kind)} tone={kindTone(column, item.kind)} />
			{/if}
			<span class="rounded-[5px] border border-border px-1.5 py-0.5 font-semibold whitespace-nowrap"
				>{app}</span
			>
			<time datetime={item.at} title={formatDateTime(item.at, i18n.locale)}
				>{formatRelative(item.at, i18n.locale)}</time
			>
		</div>
	</div>
</li>
