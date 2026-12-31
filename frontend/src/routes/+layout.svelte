<script lang="ts">
	import '@fontsource-variable/hanken-grotesk/wght.css';
	import '@fontsource-variable/newsreader/opsz.css';
	import './layout.css';
	import favicon from '#lib/assets/favicon.svg';
	import { afterNavigate, goto, invalidateAll } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { loadAccount } from '#lib/account/account.svelte.ts';
	import AccountMenu from '#lib/admin/AccountMenu.svelte';
	import JumpBox from '#lib/admin/JumpBox.svelte';
	import {
		anyRoute,
		isOn,
		navGroups,
		readerGroups,
		readerMayOpen,
		visible,
		type NavBadge,
		type StaticRoute
	} from '#lib/admin/pages.ts';
	import { logout, oidcLoginUrl } from '#lib/api/auth.ts';
	import { loadAdviceSwitch, loadSuggestionsSwitch } from '#lib/ai/switch.svelte.ts';
	import { access } from '#lib/auth/access.svelte.ts';
	import { setSignInAgainHandler, setUnauthorizedHandler } from '#lib/api/client.ts';
	import { button } from '#lib/components/classes.ts';
	import BrandMark from '#lib/components/BrandMark.svelte';
	import { loadDashboardSwitch } from '#lib/dashboard/switch.svelte.ts';
	import { loadTranscodingSwitch } from '#lib/transcoding/switch.svelte.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { pageTitle } from '#lib/title.svelte.ts';
	import { navMark } from '#lib/tour/steps.ts';
	import Tour from '#lib/tour/Tour.svelte';
	import { loadUpdateHint, updateHint } from '#lib/updates/hint.svelte.ts';
	import { CircleArrowUp } from '@lucide/svelte';
	import type { LayoutProps } from './$types';

	let { children, data }: LayoutProps = $props();

	// The login page has no navigation around it.
	const bare = $derived(isOn(page.url.pathname, resolve('/login'), true));
	const user = $derived(data.auth?.user ?? null);

	// A reader (docs/personen.md#leser) sees only the pages meant for readers; any other address
	// shows a note instead of a page whose every request the API would refuse.
	// A page that has to be switched on (the Gesamtübersicht) is in the navigation only then.
	const groups = $derived(visible(access.readOnly ? readerGroups : navGroups));
	const refused = $derived(
		!!user &&
			access.readOnly &&
			!readerMayOpen(page.url.pathname, readerGroups, resolve('/').replace(/\/$/, ''))
	);

	// A 401 anywhere means the session has ended: loading again sends the user to the login.
	setUnauthorizedHandler(() => void invalidateAll());

	// The login via Keycloak is too old for what was asked: a note offers to sign in again.
	let signInAgain = $state(false);
	setSignInAgainHandler(() => (signInAgain = true));
	afterNavigate(() => (signInAgain = false));

	function toProvider(): void {
		window.location.assign(oidcLoginUrl(page.url.pathname + page.url.search));
	}

	async function signOut(): Promise<void> {
		const atProvider = await logout().catch(() => null);
		if (atProvider) {
			// Keycloak logs out as well and sends the browser back to the login page.
			window.location.assign(atProvider);
			return;
		}
		await goto(resolve('/login'), { invalidateAll: true });
	}

	function isActive(route: StaticRoute): boolean {
		return isOn(page.url.pathname, resolve(anyRoute(route)), route === '/');
	}

	// Narrow screens: the row of entries scrolls sideways, and the entry of the page shown
	// stays in view.
	let strip = $state<HTMLElement | null>(null);
	$effect(() => {
		void page.url.pathname;
		const active = strip?.querySelector<HTMLElement>('[aria-current="page"]');
		if (!strip || !active) return;
		strip.scrollLeft = active.offsetLeft - (strip.clientWidth - active.offsetWidth) / 2;
	});

	let retrying = $state(false);
	async function retry(): Promise<void> {
		retrying = true;
		try {
			await invalidateAll();
		} finally {
			retrying = false;
		}
	}

	const sideEntry =
		'relative flex h-9 items-center gap-[0.6875rem] rounded-md px-2.5 text-sm font-semibold text-fg-muted hover:bg-surface-hover hover:text-fg';

	// The numbers next to entries (what waits on a person), kept current while logged in.
	const badges = navGroups.flatMap((group) =>
		group.entries.flatMap((entry) => (entry.badge ? [entry.badge] : []))
	);
	$effect(() => {
		if (!user) return;
		const stops = badges.map((badge) => badge.follow());
		return () => {
			for (const stop of stops) stop();
		};
	});

	// What the person has seen of the introduction, once per login (docs/einfuehrung.md).
	$effect(() => {
		void loadAccount(user);
	});

	// Whether the Gesamtübersicht is switched on, once per login; a reader cannot ask.
	$effect(() => {
		void loadDashboardSwitch(access.readOnly ? null : user);
	});

	// Whether converting with Tdarr is switched on, once per login; a reader cannot ask.
	$effect(() => {
		void loadTranscodingSwitch(access.readOnly ? null : user);
	});

	// Whether the AI features (suggestions, advice) are switched on, once per login; a reader
	// cannot ask.
	$effect(() => {
		void loadSuggestionsSwitch(access.readOnly ? null : user);
		void loadAdviceSwitch(access.readOnly ? null : user);
	});

	// Whether a newer release exists, once per login; a reader cannot ask. The top bar shows the
	// hint only when there is one (docs/updates.md).
	$effect(() => {
		void loadUpdateHint(access.readOnly ? null : user);
	});
	const newerRelease = $derived(
		user && !access.readOnly && updateHint.info?.update_available ? updateHint.info.latest : null
	);

	$effect(() => {
		document.documentElement.lang = i18n.locale;
	});
</script>

<svelte:head>
	<title>{pageTitle.current ? `${pageTitle.current} · ${t('app.name')}` : t('app.name')}</title>
	<link rel="icon" href={favicon} />
</svelte:head>

{#if bare}
	{@render children()}
{:else}
	<div class="flex min-h-screen">
		<!-- Wide screens: the navigation stands at the side, in groups. -->
		<aside
			class="sticky top-0 hidden h-screen w-58 shrink-0 flex-col border-r border-border bg-surface-sunken px-3 pt-5 pb-3 lg:flex"
		>
			<a href={resolve('/')} class="mb-4 flex items-center px-2.5">
				<BrandMark />
			</a>

			<nav aria-label={t('nav.label')} class="-mx-1 grid gap-0.5 overflow-y-auto px-1">
				{#each groups as group (group.id)}
					{#if group.label}
						<div class="px-2.5 pt-4 pb-1 text-xs font-semibold tracking-wide text-fg-faint">
							{t(group.label)}
						</div>
					{/if}
					{#each group.entries as item (item.route)}
						{@const active = isActive(item.route)}
						<a
							href={resolve(anyRoute(item.route))}
							aria-current={active ? 'page' : undefined}
							data-tour={navMark(item.route)}
							class={[sideEntry, active && 'bg-surface-hover text-fg']}
						>
							<item.icon class="size-[1.125rem] shrink-0" aria-hidden="true" />
							{t(item.label)}
							{@render count(item.badge)}
						</a>
					{/each}
				{/each}
			</nav>

			{#if user}
				<div class="mt-auto pt-4">
					<div class="border-t border-border pt-2">
						<AccountMenu {user} onsignout={signOut} />
					</div>
				</div>
			{/if}
		</aside>

		<div class="flex min-w-0 flex-1 flex-col">
			<header
				class="sticky top-0 z-20 flex h-14 items-center gap-1.5 border-b border-border bg-surface px-4 lg:h-16 lg:gap-4 lg:px-8 uw:frame-x"
			>
				<a href={resolve('/')} class="mr-auto lg:hidden">
					<BrandMark />
				</a>
				<JumpBox />
				{#if newerRelease}
					<a
						href={resolve('/system')}
						title={t('updates.nav.title', { version: newerRelease.version })}
						class="flex h-9 shrink-0 items-center gap-2 rounded-md px-2 text-sm font-semibold text-fg-muted hover:bg-surface-hover hover:text-fg"
					>
						<CircleArrowUp class="size-4 shrink-0 text-accent" aria-hidden="true" />
						<span class="sr-only sm:not-sr-only">
							{t('updates.nav', { version: newerRelease.version })}
						</span>
					</a>
				{/if}
				{#if user}
					<div class="lg:hidden">
						<AccountMenu {user} compact onsignout={signOut} />
					</div>
				{/if}
			</header>

			<!-- Narrow screens: the entries in one row that scrolls sideways, without the headings. -->
			<nav
				bind:this={strip}
				aria-label={t('nav.label')}
				class="relative flex gap-1 overflow-x-auto border-b border-border bg-surface-sunken px-2 py-1.5 lg:hidden"
			>
				{#each groups as group (group.id)}
					{#each group.entries as item (item.route)}
						{@const active = isActive(item.route)}
						<a
							href={resolve(anyRoute(item.route))}
							aria-current={active ? 'page' : undefined}
							data-tour={navMark(item.route)}
							class={[
								'relative flex h-9 shrink-0 items-center gap-2 rounded-md px-2.5 text-sm font-semibold whitespace-nowrap',
								active ? 'bg-surface-hover text-fg' : 'text-fg-muted'
							]}
						>
							<item.icon class="size-[1.0625rem] shrink-0" aria-hidden="true" />
							{t(item.label)}
							{@render count(item.badge)}
						</a>
					{/each}
				{/each}
			</nav>

			<main class="min-w-0 flex-1 px-4 py-6 lg:px-8 lg:py-7 uw:frame-x">
				{#if data.auth && refused}
					<div
						class="grid max-w-xl justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4"
						role="alert"
					>
						<p>{t('nav.readerOnly')}</p>
						<a href={resolve('/')} class="text-sm link">
							{t('nav.readerOnly.back')}
						</a>
					</div>
				{:else if data.auth}
					{@render children()}
				{:else}
					<!-- The login state could not be asked for: nothing on a page would load either. -->
					<div
						class="grid max-w-xl justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4"
						role="alert"
					>
						<p class="text-danger">{t('error.network')}</p>
						<button
							type="button"
							onclick={retry}
							disabled={retrying}
							class="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-accent-fg disabled:opacity-50"
						>
							{t('common.retry')}
						</button>
					</div>
				{/if}
			</main>
		</div>
	</div>

	{#if signInAgain}
		<div
			role="alert"
			class="fixed inset-x-4 bottom-4 z-30 mx-auto grid max-w-xl justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4 shadow-lg"
		>
			<p>{t('auth.signInAgain')}</p>
			<div class="flex flex-wrap gap-2">
				<button type="button" onclick={toProvider} class={button.primary}>
					{t('auth.signInAgain.now')}
				</button>
				<button type="button" onclick={() => (signInAgain = false)} class={button.quiet}>
					{t('auth.signInAgain.later')}
				</button>
			</div>
		</div>
	{/if}

	{#if user && !access.readOnly}
		<Tour />
	{/if}
{/if}

{#snippet count(badge: NavBadge | undefined)}
	{#if badge?.count}
		<span
			class="ml-auto inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-warn px-1.5 text-[0.6875rem] font-bold text-surface tabular-nums"
			aria-hidden="true">{badge.count}</span
		>
		<span class="sr-only">{t(badge.label, { count: badge.count })}</span>
	{/if}
{/snippet}
