<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import {
		getWebhook,
		installWebhook,
		renewWebhook,
		type Connection,
		type ConnectionKindInfo,
		type WebhookAccess,
		type WebhookInstall
	} from '#lib/api/connections.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import { getSection, type GeneralSettings } from '#lib/api/settings.ts';
	import { button, input } from '#lib/components/classes.ts';
	import CopyField from '#lib/components/CopyField.svelte';
	import { formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { CircleAlert, CircleCheck } from '@lucide/svelte';
	import { onMount } from 'svelte';
	import { filmarrAddress, isAddress, webhookUrl } from './webhook.ts';

	/**
	 * How the service tells Filmarr about changes: the address and the secret to copy, and for
	 * Radarr, Sonarr and Seerr a button that enters both in the service. The secret is only
	 * fetched once the panel is opened.
	 */
	let {
		info,
		connection,
		open = false,
		address = $bindable('')
	}: {
		info: ConnectionKindInfo;
		connection: Connection;
		/** Open from the start (the setup assistant). */
		open?: boolean;
		/** How the service reaches Filmarr. Empty: the address from the settings, else the
		 * browser's. Bound in the setup assistant, so that it is typed once for all services. */
		address?: string;
	} = $props();

	let access = $state<WebhookAccess | null>(null);
	let loading = false;
	let loadProblem = $state('');
	let unreadable = $state(false);
	let installing = $state(false);
	let installed = $state<WebhookInstall | null>(null);
	let installProblem = $state('');
	let renewing = $state(false);
	let confirmRenew = $state(false);

	const id = $props.id();
	const manager = $derived(info.kind === 'radarr' || info.kind === 'sonarr');
	const url = $derived(access && isAddress(address) ? webhookUrl(address, access.path) : '');
	const addressError = $derived(address.trim() !== '' && !isAddress(address));

	function describe(cause: unknown): string {
		const said = problemOf(cause);
		if (said.status === null) return t('error.network');
		return said.message ?? t('error.http', { status: said.status });
	}

	async function load(): Promise<void> {
		if (loading) return;
		loading = true;
		loadProblem = '';
		unreadable = false;
		try {
			const [webhook, general] = await Promise.all([
				getWebhook(connection.id),
				getSection<GeneralSettings>('general').catch(() => null)
			]);
			if (!address) address = filmarrAddress(general?.public_url, window.location.origin);
			access = webhook;
		} catch (cause) {
			if (cause instanceof ApiError && cause.status === 409) unreadable = true;
			else loadProblem = describe(cause);
		} finally {
			loading = false;
		}
	}

	// Open from the start: the secret is wanted at once.
	onMount(() => {
		if (open) void load();
	});

	function toggled(event: Event): void {
		if ((event.currentTarget as HTMLDetailsElement).open && !access) void load();
	}

	async function install(replace = false): Promise<void> {
		if (installing || !isAddress(address)) return;
		installing = true;
		installed = null;
		installProblem = '';
		try {
			installed = await installWebhook(connection.id, { address: address.trim(), replace });
		} catch (cause) {
			installProblem = describe(cause);
		} finally {
			installing = false;
		}
	}

	async function renew(): Promise<void> {
		if (renewing) return;
		renewing = true;
		confirmRenew = false;
		installed = null;
		try {
			access = await renewWebhook(connection.id);
			unreadable = false;
			if (!address) address = filmarrAddress(null, window.location.origin);
		} catch (cause) {
			loadProblem = describe(cause);
		} finally {
			renewing = false;
		}
	}
</script>

<details {open} ontoggle={toggled} class="group rounded-md border border-border">
	<summary
		class="flex cursor-pointer flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2 text-sm"
	>
		<span class="font-medium">{t('connections.webhook.title')}</span>
		<span class="text-fg-muted">
			{connection.last_webhook_at
				? t('connections.webhook.lastReceived', {
						when: formatRelative(connection.last_webhook_at, i18n.locale)
					})
				: t('connections.webhook.never')}
		</span>
	</summary>

	<div class="grid grid-cols-[minmax(0,1fr)] gap-4 border-t border-border px-3 py-3">
		<p class="text-sm text-fg-muted">{t('connections.webhook.text', { name: connection.name })}</p>

		{#if unreadable}
			<p class="text-sm text-danger" role="alert">{t('connections.webhook.secretError')}</p>
		{:else if loadProblem}
			<div class="grid justify-items-start gap-2" role="alert">
				<p class="text-sm text-danger">{loadProblem}</p>
				<button type="button" onclick={load} class={button.smallSecondary}>
					{t('common.retry')}
				</button>
			</div>
		{:else if !access}
			<p class="text-sm text-fg-muted">{t('common.loading')}</p>
		{:else}
			<div class="grid gap-1">
				<label for={`${id}-address`} class="text-sm font-medium">
					{t('connections.webhook.address', { name: connection.name })}
				</label>
				<input
					id={`${id}-address`}
					type="url"
					bind:value={address}
					spellcheck="false"
					autocomplete="off"
					autocapitalize="none"
					aria-describedby={`${id}-address-hint`}
					aria-invalid={addressError ? 'true' : undefined}
					class={[input, 'min-w-0', addressError && 'border-danger']}
				/>
				<div id={`${id}-address-hint`} class="grid gap-0.5 text-sm">
					{#if addressError}<p class="text-danger">{t('settings.error.url')}</p>{/if}
					<p class="text-fg-muted">
						{t('connections.webhook.address.hint', { name: connection.name })}
					</p>
				</div>
			</div>

			{#if url}
				<CopyField label={t('connections.webhook.url')} value={url} />
			{/if}
			{#if manager}
				<div
					class="grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-[minmax(0,12rem)_minmax(0,1fr)]"
				>
					<CopyField label={t('connections.webhook.username')} value={access.username} />
					<CopyField label={t('connections.webhook.password')} value={access.password} />
				</div>
			{:else}
				<CopyField label={t('connections.webhook.header')} value={access.authorization} />
			{/if}

			{#if info.installs_webhook}
				<div class="grid justify-items-start gap-2">
					<button
						type="button"
						onclick={() => install()}
						disabled={installing || !url || !connection.enabled}
						class={button.secondary}
					>
						{installing
							? t('connections.webhook.installing')
							: t('connections.webhook.install', { name: connection.name })}
					</button>
					<p class="text-sm text-fg-muted">
						{manager
							? t('connections.webhook.hint.manager', { name: connection.name })
							: t('connections.webhook.hint.seerr')}
					</p>
				</div>
			{/if}

			{#if installed}
				<div
					role={installed.ok ? 'status' : 'alert'}
					class={[
						'flex gap-2 rounded-md border px-3 py-2 text-sm',
						installed.ok ? 'border-ok text-ok' : 'border-danger text-danger'
					]}
				>
					{#if installed.ok}
						<CircleCheck class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
					{:else}
						<CircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
					{/if}
					<div class="grid min-w-0 gap-1">
						{#if installed.ok}
							<p class="font-medium">
								{t('connections.webhook.installed', { name: connection.name })}
							</p>
						{:else}
							<p class="font-medium">
								{installed.in_use
									? t('connections.webhook.inUse')
									: t('connections.webhook.installFailed')}
							</p>
							<p class="[overflow-wrap:anywhere] text-fg">{installed.message}</p>
							{#if installed.in_use}
								<div>
									<button
										type="button"
										onclick={() => install(true)}
										disabled={installing}
										class={button.smallDanger}
									>
										{t('connections.webhook.replace')}
									</button>
								</div>
							{/if}
						{/if}
					</div>
				</div>
			{:else if installProblem}
				<p class="text-sm text-danger" role="alert">{installProblem}</p>
			{/if}

			{#if manager}
				<p class="text-sm text-fg-muted">
					{t('connections.webhook.manual.manager', { name: connection.name })}
				</p>
			{:else if info.kind === 'jellyfin'}
				<p class="text-sm text-fg-muted">{t('connections.webhook.manual.jellyfin')}</p>
			{/if}
		{/if}

		{#if access || unreadable}
			<div class="flex flex-wrap items-center gap-2 border-t border-border pt-3">
				{#if confirmRenew}
					<button type="button" onclick={renew} class={button.smallDanger}>
						{t('connections.webhook.renewConfirm')}
					</button>
					<button type="button" onclick={() => (confirmRenew = false)} class={button.smallQuiet}>
						{t('connections.keep')}
					</button>
					<p class="text-sm text-fg-muted">{t('connections.webhook.renewHint')}</p>
				{:else}
					<button
						type="button"
						onclick={() => (unreadable ? renew() : (confirmRenew = true))}
						disabled={renewing}
						class={button.smallWarn}
					>
						{t('connections.webhook.renew')}
					</button>
				{/if}
			</div>
		{/if}
	</div>
</details>
