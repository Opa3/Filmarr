<script lang="ts">
	import { getAuthSettings, type OidcSettings, type RoleMapping } from '#lib/api/auth.ts';
	import { ApiError } from '#lib/api/client.ts';
	import AdminMapping from '#lib/auth/AdminMapping.svelte';
	import ApiKeyCard from '#lib/auth/ApiKeyCard.svelte';
	import PasswordForm from '#lib/auth/PasswordForm.svelte';
	import SessionsCard from '#lib/auth/SessionsCard.svelte';
	import { oidc } from '#lib/auth/oidc.ts';
	import { button } from '#lib/components/classes.ts';
	import CopyField from '#lib/components/CopyField.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';
	import { resolve } from '$app/paths';
	import { onMount } from 'svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	// Everything about the login comes in one answer; each card then keeps its own part current.
	let keycloak = $state<OidcSettings | null>(null);
	let mappings = $state<RoleMapping[]>([]);
	let adminUsername = $state('');
	let apiKeySet = $state(false);
	let error = $state<ApiError | null>(null);

	async function load(): Promise<void> {
		error = null;
		try {
			const settings = await getAuthSettings();
			mappings = settings.mappings;
			adminUsername = settings.admin_username;
			apiKeySet = settings.api_key_set;
			keycloak = settings.oidc;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	onMount(load);

	// After a login via Keycloak the current password is not asked for: that is the way to
	// replace a forgotten one.
	const needsCurrent = $derived(data.auth?.user?.method !== 'oidc');
</script>

{#if error}
	<div
		class="grid justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4"
		role="alert"
	>
		<p class="text-danger">
			{error.status === null ? t('error.network') : t('error.http', { status: error.status })}
		</p>
		<button type="button" onclick={load} class={button.primary}>{t('common.retry')}</button>
	</div>
{:else if !keycloak}
	<p class="text-fg-muted">{t('common.loading')}</p>
{:else}
	<SectionForm
		def={oidc}
		initial={keycloak}
		onsaved={(saved) => (keycloak = saved as unknown as OidcSettings)}
	>
		{#snippet after(saved, form)}
			{#if form.flags.enabled && mappings.length === 0}
				<p class="rounded-md border border-warn px-3 py-2 text-sm text-warn" role="status">
					{t('security.oidc.noMapping')}
				</p>
			{/if}
			<div class="grid grid-cols-[minmax(0,1fr)] gap-4 border-t border-border pt-4">
				<CopyField
					label={t('security.oidc.redirectUri')}
					value={String(saved.redirect_uri ?? '')}
				/>
				<CopyField
					label={t('security.oidc.postLogoutUri')}
					value={String(saved.post_logout_redirect_uri ?? '')}
				/>
				<p class="text-sm text-fg-muted">
					{t('security.oidc.addressHint')}
					<a href={resolve('/settings/general')} class="link">{t('security.oidc.addressLink')}</a>
				</p>
			</div>
		{/snippet}
	</SectionForm>

	<AdminMapping bind:mappings />

	<PasswordForm username={adminUsername} {needsCurrent} providerName={keycloak.provider_name} />

	<ApiKeyCard bind:isSet={apiKeySet} />

	<SessionsCard />
{/if}
