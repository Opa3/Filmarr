<script lang="ts">
	import { goto, invalidateAll } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { login, oidcLoginUrl, safeNext, setup } from '#lib/api/auth.ts';
	import { authProblem, codeText } from '#lib/auth/errors.ts';
	import BrandMark from '#lib/components/BrandMark.svelte';
	import { i18n, localeNames, locales, t } from '#lib/i18n/index.svelte.ts';
	import { providePageTitle } from '#lib/title.svelte.ts';
	import { KeyRound, ShieldOff } from '@lucide/svelte';
	import { untrack } from 'svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const auth = $derived(data.auth);
	const next = $derived(safeNext(page.url.searchParams.get('next')));
	/** Why Keycloak sent the browser back without a login (`oidc_<reason>`). */
	const oidcError = $derived(page.url.searchParams.get('error'));
	/**
	 * Logged in at Keycloak, but no mapping makes the account an admin: the page says "no access"
	 * instead of offering the same login again.
	 */
	const noAccess = $derived(oidcError === 'oidc_forbidden');

	providePageTitle(() =>
		noAccess
			? t('auth.noAccess.title')
			: auth?.setup_required
				? t('auth.setup.title')
				: t('auth.login.title')
	);

	// At the first start "admin" is the suggestion. Later the field stays empty: the name was
	// chosen then, and the browser fills in what it has stored.
	let username = $state(untrack(() => (data.auth?.setup_required ? 'admin' : '')));
	let password = $state('');
	let passwordRepeat = $state('');
	let setupCode = $state('');
	let busy = $state(false);
	let error = $state<string | null>(null);

	function message(code: string | null | undefined): string {
		return t(codeText(code).key);
	}

	function describe(cause: unknown): string {
		const text = authProblem(cause);
		return t(text.key, text.params);
	}

	// Keycloak only, if so configured: straight there, unless the form is asked for (`?local`)
	// or Keycloak just sent the browser back with an error.
	$effect(() => {
		if (
			auth?.oidc.auto_redirect &&
			!auth.setup_required &&
			!oidcError &&
			!page.url.searchParams.has('local')
		) {
			window.location.assign(oidcLoginUrl(next));
		}
	});

	async function submit(event: SubmitEvent): Promise<void> {
		event.preventDefault();
		error = null;
		if (auth?.setup_required && password !== passwordRepeat) {
			error = message('mismatch');
			return;
		}
		busy = true;
		try {
			if (auth?.setup_required) await setup(setupCode.trim(), username, password);
			else await login(username, password);
			password = '';
			passwordRepeat = '';
			// eslint-disable-next-line svelte/no-navigation-without-resolve -- checked by safeNext()
			await goto(next, { invalidateAll: true });
		} catch (cause) {
			error = describe(cause);
		} finally {
			busy = false;
		}
	}

	const inputClass =
		'w-full rounded-md border border-border bg-surface px-3 py-2 text-fg focus:border-accent focus:outline-none';
</script>

<main class="flex min-h-screen items-center justify-center p-4">
	<div class="grid w-full max-w-sm gap-6">
		<div class="flex justify-center"><BrandMark large /></div>

		{#if noAccess}
			<section
				class="grid justify-items-start gap-4 rounded-lg border border-border bg-surface-raised p-6"
			>
				<ShieldOff class="size-8 text-fg-muted" aria-hidden="true" />
				<h1 class="text-lg font-semibold">{t('auth.noAccess.title')}</h1>
				<p class="text-sm text-fg-muted">
					{t('auth.noAccess.text', { provider: auth?.oidc.provider_name ?? 'Keycloak' })}
				</p>
				<a
					href={resolve('/login?local')}
					class="rounded-md border border-border bg-surface px-3 py-2 text-sm font-medium hover:bg-surface-sunken"
				>
					{t('auth.noAccess.other')}
				</a>
			</section>
		{:else}
			<section class="grid gap-5 rounded-lg border border-border bg-surface-raised p-6">
				<h1 class="text-lg font-semibold">
					{auth?.setup_required ? t('auth.setup.title') : t('auth.login.title')}
				</h1>

				{#if oidcError}
					<p class="text-sm text-danger" role="alert">{message(oidcError)}</p>
				{/if}

				{#if !auth}
					<div class="grid justify-items-start gap-3" role="alert">
						<p class="text-sm text-danger">{t('error.network')}</p>
						<button
							type="button"
							onclick={() => void invalidateAll()}
							class="rounded-md bg-accent px-3 py-2 text-sm font-medium text-accent-fg"
						>
							{t('common.retry')}
						</button>
					</div>
				{:else}
					{#if auth.oidc.enabled && !auth.setup_required}
						<a
							href={oidcLoginUrl(next)}
							rel="external"
							class="flex items-center justify-center gap-2 rounded-md bg-accent px-3 py-2 font-medium text-accent-fg"
						>
							<KeyRound class="size-4" aria-hidden="true" />
							{t('auth.login.withProvider', { provider: auth.oidc.provider_name })}
						</a>
						<p class="text-center text-sm text-fg-muted">{t('auth.login.local')}</p>
					{/if}

					{#if auth.setup_required}
						<p class="text-sm text-fg-muted">{t('auth.setup.intro')}</p>
					{/if}

					<form class="grid gap-4" onsubmit={submit}>
						{#if auth.setup_required}
							<div class="grid gap-1 text-sm">
								<label for="setup-code">{t('auth.setup.code')}</label>
								<input
									id="setup-code"
									bind:value={setupCode}
									required
									autocomplete="off"
									autocapitalize="characters"
									spellcheck="false"
									aria-describedby="setup-code-hint"
									class="{inputClass} font-mono uppercase"
								/>
								<p id="setup-code-hint" class="text-fg-muted">{t('auth.setup.codeHint')}</p>
							</div>
						{/if}
						<div class="grid gap-1 text-sm">
							<label for="username">{t('auth.username')}</label>
							<input
								id="username"
								bind:value={username}
								required
								autocomplete="username"
								autocapitalize="none"
								spellcheck="false"
								class={inputClass}
							/>
						</div>
						<div class="grid gap-1 text-sm">
							<label for="password">{t('auth.password')}</label>
							<input
								id="password"
								type="password"
								bind:value={password}
								required
								autocomplete={auth.setup_required ? 'new-password' : 'current-password'}
								aria-describedby={auth.setup_required ? 'password-hint' : undefined}
								class={inputClass}
							/>
							{#if auth.setup_required}
								<p id="password-hint" class="text-fg-muted">{t('auth.passwordRules')}</p>
							{/if}
						</div>
						{#if auth.setup_required}
							<div class="grid gap-1 text-sm">
								<label for="password-repeat">{t('auth.passwordRepeat')}</label>
								<input
									id="password-repeat"
									type="password"
									bind:value={passwordRepeat}
									required
									autocomplete="new-password"
									class={inputClass}
								/>
							</div>
						{/if}

						{#if error}
							<p class="text-sm text-danger" role="alert">{error}</p>
						{/if}

						<button
							type="submit"
							disabled={busy}
							class={[
								'rounded-md px-3 py-2 font-medium disabled:opacity-60',
								auth.oidc.enabled && !auth.setup_required
									? 'border border-border bg-surface text-fg hover:bg-surface-sunken'
									: 'bg-accent text-accent-fg'
							]}
						>
							{auth.setup_required ? t('auth.setup.submit') : t('auth.login.submit')}
						</button>
					</form>
				{/if}
			</section>
		{/if}

		<label class="flex items-center justify-center gap-2 text-sm text-fg-muted">
			{t('language.label')}
			<select
				bind:value={i18n.locale}
				class="rounded-md border border-border bg-surface-raised px-2 py-1 text-fg"
			>
				{#each locales as locale (locale)}
					<option value={locale}>{localeNames[locale]}</option>
				{/each}
			</select>
		</label>
	</div>
</main>
