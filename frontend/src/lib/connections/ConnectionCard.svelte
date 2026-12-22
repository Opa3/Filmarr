<script lang="ts">
	import {
		deleteConnection,
		getConnection,
		testConnection,
		updateConnection,
		type Connection,
		type ConnectionKindInfo
	} from '#lib/api/connections.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { isFailing, kindTexts, stateView } from './kinds.ts';
	import WebhookPanel from './WebhookPanel.svelte';

	/**
	 * One service: its state, the version it reports and the last error, and what can be done
	 * with the connection. Without a connection: what the service is for and a way to set it up.
	 * Deleting is offered once the connection is switched off, with a second click.
	 */
	let {
		info,
		connection,
		onedit,
		onchanged,
		webhookOpen = false,
		webhookAddress = $bindable('')
	}: {
		info: ConnectionKindInfo;
		connection: Connection | null;
		/** Open the dialog for this service. */
		onedit: () => void;
		/** The connection as it is now; `null` once it is deleted. */
		onchanged: (connection: Connection | null) => void;
		/** The webhook part is open from the start (the setup assistant). */
		webhookOpen?: boolean;
		/** How the service reaches Filmarr, see `WebhookPanel`. */
		webhookAddress?: string;
	} = $props();

	let busy = $state<'check' | 'switch' | 'delete' | null>(null);
	let confirmDelete = $state(false);
	let problem = $state('');

	const texts = $derived(kindTexts[info.kind]);
	const view = $derived(connection ? stateView(connection) : null);
	const failing = $derived(connection ? isFailing(connection) : false);

	function describe(cause: unknown): string {
		const said = problemOf(cause);
		if (said.status === null) return t('error.network');
		return said.message ?? t('error.http', { status: said.status });
	}

	async function run(
		kind: 'check' | 'switch' | 'delete',
		work: () => Promise<void>
	): Promise<void> {
		if (busy) return;
		busy = kind;
		problem = '';
		try {
			await work();
		} catch (cause) {
			problem = describe(cause);
		} finally {
			busy = null;
		}
	}

	function checkNow(): Promise<void> {
		return run('check', async () => {
			if (!connection) return;
			await testConnection(connection.id);
			// The check stored what it found: show the connection as it is now.
			onchanged(await getConnection(connection.id));
		});
	}

	function switchTo(enabled: boolean): Promise<void> {
		return run('switch', async () => {
			if (!connection) return;
			confirmDelete = false;
			onchanged(await updateConnection(connection.id, { enabled }));
		});
	}

	function remove(): Promise<void> {
		return run('delete', async () => {
			if (!connection) return;
			await deleteConnection(connection.id);
			confirmDelete = false;
			onchanged(null);
		});
	}
</script>

<Card id={`connection-${info.kind}`} title={connection?.name ?? info.label} text={t(texts.purpose)}>
	{#if !connection}
		<p class="text-sm text-fg-muted">{t('connections.notSet')} {t(texts.apiKey)}</p>
		<div>
			<button type="button" onclick={onedit} class={button.primary}>
				{t('connections.setUp')}
			</button>
		</div>
	{:else}
		<dl
			class="grid grid-cols-2 gap-x-8 gap-y-3 text-sm sm:grid-cols-[8.5rem_minmax(0,11rem)_8.5rem_minmax(0,1fr)] uw:grid-cols-3"
		>
			<div class="grid content-start justify-items-start gap-1">
				<dt class="text-fg-muted">{t('connections.stateLabel')}</dt>
				<dd>
					{#if view}<StatusBadge label={t(view.label)} tone={view.tone} />{/if}
				</dd>
			</div>
			<div class="grid content-start gap-0.5">
				<dt class="text-fg-muted">{t('connections.version')}</dt>
				<dd
					class={[
						'[overflow-wrap:anywhere]',
						connection.version ? 'text-lg leading-snug font-semibold' : 'text-fg-muted'
					]}
				>
					{connection.version ?? t('connections.versionUnknown')}
				</dd>
				{#if connection.instance_name && connection.instance_name !== connection.name}
					<dd class="text-fg-muted">
						{t('connections.instance')}: {connection.instance_name}
					</dd>
				{/if}
			</div>
			<div class="grid content-start gap-0.5">
				<dt class="text-fg-muted">{t('connections.checked')}</dt>
				<dd>
					{#if connection.checked_at}
						<time
							datetime={connection.checked_at}
							title={formatDateTime(connection.checked_at, i18n.locale)}
						>
							{formatRelative(connection.checked_at, i18n.locale)}
						</time>
					{:else}
						<span class="text-fg-muted">{t('connections.never')}</span>
					{/if}
				</dd>
			</div>
			<div class="col-span-2 grid content-start gap-0.5 sm:col-span-1 uw:col-span-3">
				<dt class="text-fg-muted">{t('connections.address')}</dt>
				<dd class="[overflow-wrap:anywhere]">
					<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- a service outside Filmarr -->
					<a href={connection.link_url} class="link" target="_blank" rel="external noreferrer"
						>{connection.link_url}</a
					>
				</dd>
			</div>
		</dl>

		{#if !connection.enabled}
			<p class="rounded-md border border-border px-3 py-2 text-sm text-fg-muted">
				{t('connections.off.text')}
			</p>
		{:else if connection.state === 'no_adapter'}
			<p class="rounded-md border border-border px-3 py-2 text-sm text-fg-muted">
				{t('connections.noAdapter.text', { name: connection.name })}
			</p>
		{:else if failing && connection.last_error}
			<div class="grid gap-0.5 rounded-md border border-danger px-3 py-2 text-sm" role="status">
				<p class="font-medium text-danger">{t('connections.lastError')}</p>
				<p class="[overflow-wrap:anywhere]">{connection.last_error}</p>
				{#if connection.last_ok_at}
					<p class="text-fg-muted">
						{t('connections.lastOk', {
							when: formatRelative(connection.last_ok_at, i18n.locale)
						})}
					</p>
				{/if}
			</div>
		{/if}

		{#if info.webhooks}
			{#key connection.id}
				<WebhookPanel {info} {connection} open={webhookOpen} bind:address={webhookAddress} />
			{/key}
		{/if}

		<div class="flex flex-wrap items-center gap-2 border-t border-border pt-4">
			<button type="button" onclick={onedit} class={button.secondary}>
				{t('connections.edit')}
			</button>
			{#if connection.enabled}
				<button type="button" onclick={checkNow} disabled={busy !== null} class={button.secondary}>
					{busy === 'check' ? t('connections.checking') : t('connections.checkNow')}
				</button>
				<button
					type="button"
					onclick={() => switchTo(false)}
					disabled={busy !== null}
					class={button.quiet}
				>
					{t('connections.disable')}
				</button>
			{:else}
				<button
					type="button"
					onclick={() => switchTo(true)}
					disabled={busy !== null}
					class={button.secondary}
				>
					{t('connections.enable')}
				</button>
				{#if confirmDelete}
					<button type="button" onclick={remove} disabled={busy !== null} class={button.danger}>
						{t('connections.deleteConfirm')}
					</button>
					<button type="button" onclick={() => (confirmDelete = false)} class={button.quiet}>
						{t('connections.keep')}
					</button>
				{:else}
					<button type="button" onclick={() => (confirmDelete = true)} class={button.quiet}>
						{t('connections.delete')}
					</button>
				{/if}
			{/if}
		</div>
		{#if confirmDelete}
			<p class="-mt-2 text-sm text-fg-muted">{t('connections.deleteHint')}</p>
		{/if}
		{#if problem}
			<p class="text-sm text-danger" role="alert">{problem}</p>
		{/if}
	{/if}
</Card>
