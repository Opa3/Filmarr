<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { noUnwatchedFilters, twoMonths, unwatchedFilterSearch } from './unwatched.ts';

	/**
	 * The two views of the page "Wiedergaben": the history, and what nobody has watched for a
	 * while. The second starts with two months, as asked for the cleanup.
	 */
	const unwatched = resolve('/playback/unwatched');
	const start = unwatchedFilterSearch({ ...noUnwatchedFilters, idle: twoMonths });
	const onUnwatched = $derived(page.url.pathname.replace(/\/+$/, '') === unwatched);
	const tabs = $derived([
		{ href: resolve('/playback'), label: t('playback.tabs.history'), active: !onUnwatched },
		{ href: `${unwatched}${start}`, label: t('playback.tabs.unwatched'), active: onUnwatched }
	]);
</script>

<nav
	aria-label={t('playback.tabs.label')}
	class="flex gap-1 overflow-x-auto border-b border-border"
>
	{#each tabs as tab (tab.href)}
		<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved, plus a query -->
		<a
			href={tab.href}
			aria-current={tab.active ? 'page' : undefined}
			class={[
				'-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap',
				tab.active
					? 'border-accent text-fg'
					: 'border-transparent text-fg-muted hover:border-border hover:text-fg'
			]}>{tab.label}</a
		>
		<!-- eslint-enable svelte/no-navigation-without-resolve -->
	{/each}
</nav>
