<script lang="ts">
	import { anyRoute, isOn, settingsTabs } from '#lib/admin/pages.ts';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import SettingsSearch from '#lib/settings/search/SettingsSearch.svelte';
	import { idOf, reveal } from '#lib/settings/search/reveal.ts';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	// The row of tabs scrolls sideways on a narrow screen; the tab shown stays in view.
	let row = $state<HTMLElement | null>(null);
	$effect(() => {
		void page.url.pathname;
		const active = row?.querySelector<HTMLElement>('[aria-current="page"]');
		if (!row || !active) return;
		row.scrollLeft = active.offsetLeft - (row.clientWidth - active.offsetWidth) / 2;
	});

	// A hit of the search (also one from the other app) arrives with the anchor of the setting in
	// the address: scroll there, mark it and enter it as soon as the form has loaded.
	$effect(() => {
		void page.url.pathname;
		const id = idOf(page.url.hash);
		if (id) return reveal(id);
	});
</script>

<PageHeader title={t('settings.title')} />

<div class="max-w-3xl">
	<SettingsSearch />
</div>

<!-- The tabs come from src/lib/admin/tabs/: every page of the settings brings its own. -->
<nav
	bind:this={row}
	aria-label={t('settings.tab.label')}
	data-tour="settings-tabs"
	class="relative mb-6 flex gap-1 overflow-x-auto border-b border-border"
>
	{#each settingsTabs as tab (tab.route)}
		{@const active = isOn(page.url.pathname, resolve(anyRoute(tab.route)))}
		<a
			href={resolve(anyRoute(tab.route))}
			aria-current={active ? 'page' : undefined}
			class={[
				'-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap',
				active
					? 'border-accent text-fg'
					: 'border-transparent text-fg-muted hover:border-border hover:text-fg'
			]}
		>
			{t(tab.label)}
		</a>
	{/each}
</nav>

<div class="uw-cards grid max-w-3xl grid-cols-[minmax(0,1fr)] gap-6">
	{@render children()}
</div>
