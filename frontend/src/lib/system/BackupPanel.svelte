<script lang="ts">
	import { problemOf } from '#lib/api/problems.ts';
	import {
		backupUrl,
		cancelRestore,
		createBackup,
		deleteBackup,
		listBackups,
		restartNow,
		restoreBackup,
		uploadBackup,
		waitUntilBack,
		type Backup,
		type SystemStatus
	} from '#lib/api/system.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import RowList from '#lib/components/RowList.svelte';
	import { formatBytes, formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { backupReason, restoreWarning } from './labels.ts';

	/**
	 * The backups in /config/backups: make one now, upload one (also from another Filmarr, for a
	 * move), download, delete and restore one. Deleting and restoring take a second click. A
	 * restore is marked and runs at the next start, before the migrations; where Filmarr can
	 * restart itself it does so at once, and the page waits until it is back.
	 */
	let {
		status,
		onchange
	}: {
		/** For `can_restart`, the marked restore and what the last start did with one. */
		status: SystemStatus | null;
		/** The marked restore changed: the page loads the status again. */
		onchange: () => void;
	} = $props();

	let backups = $state<Backup[] | null>(null);
	let problem = $state<string | null>(null);
	let busy = $state(false);
	/** Name of the backup whose deletion waits for the second click. */
	let confirming = $state<string | null>(null);
	/** Name of the backup whose restore waits for the second click. */
	let restoring = $state<string | null>(null);
	/** Name of the backup that was just uploaded and checked. */
	let uploaded = $state<string | null>(null);
	let uploading = $state(false);
	/** `waiting`: Filmarr restores and restarts, the page loads anew once it is back. */
	let restart = $state<'waiting' | 'timeout' | null>(null);
	let picker = $state<HTMLInputElement | null>(null);

	const pending = $derived(status?.pending_restore ?? null);
	const restored = $derived(status?.restored ?? null);

	async function load(): Promise<void> {
		try {
			backups = await listBackups();
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
	}

	$effect(() => {
		void load();
	});

	async function run(action: () => Promise<unknown>): Promise<void> {
		if (busy) return;
		busy = true;
		try {
			await action();
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		} finally {
			busy = false;
			confirming = null;
			await load();
		}
	}

	function reason(backup: Backup): string {
		const text = backupReason(backup);
		return text ? t(text.key, text.params) : backup.label || backup.name;
	}

	async function upload(event: Event): Promise<void> {
		const input = event.currentTarget as HTMLInputElement;
		const file = input.files?.[0];
		input.value = '';
		if (!file || busy) return;
		busy = true;
		uploading = true;
		try {
			const backup = await uploadBackup(file);
			problem = null;
			uploaded = backup.name;
			restoring = backup.name;
			confirming = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		} finally {
			busy = false;
			uploading = false;
			await load();
		}
	}

	/** Mark the backup; restart at once where Filmarr can, and wait until it is back. */
	async function restore(backup: Backup): Promise<void> {
		if (busy || !status) return;
		const startedAt = status.started_at;
		busy = true;
		try {
			const marked = await restoreBackup(backup.name, status.can_restart);
			problem = null;
			restoring = null;
			if (marked.restarting) {
				restart = 'waiting';
				if (await waitUntilBack(startedAt)) window.location.reload();
				else restart = 'timeout';
				return;
			}
			onchange();
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		} finally {
			busy = false;
		}
	}

	async function restartForPending(): Promise<void> {
		if (busy || !status) return;
		const startedAt = status.started_at;
		busy = true;
		try {
			await restartNow();
			restart = 'waiting';
			if (await waitUntilBack(startedAt)) window.location.reload();
			else restart = 'timeout';
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		} finally {
			busy = false;
		}
	}

	async function dropPending(): Promise<void> {
		await run(cancelRestore);
		onchange();
	}

	function when(backup: Backup): string {
		return formatDateTime(backup.created_at, i18n.locale);
	}
</script>

<Card id="backups" title={t('system.backups')} text={t('system.backups.help')} flush>
	{#snippet actions()}
		<input
			bind:this={picker}
			type="file"
			accept=".tar,application/x-tar"
			class="hidden"
			onchange={upload}
		/>
		<button
			type="button"
			disabled={busy || restart !== null}
			onclick={() => picker?.click()}
			class={button.secondary}
		>
			{uploading ? t('system.backups.uploading') : t('system.backups.upload')}
		</button>
		<button
			type="button"
			disabled={busy || restart !== null}
			onclick={() => run(createBackup)}
			class={button.secondary}
		>
			{t('system.backups.create')}
		</button>
	{/snippet}

	{#if restart === 'waiting'}
		<p class="border-b border-border px-4 py-3 text-sm text-fg-muted" aria-live="polite">
			{t('system.restore.working')}
		</p>
	{:else if restart === 'timeout'}
		<p class="border-b border-border px-4 py-3 text-sm text-danger" role="alert">
			{t('system.restart.timeout')}
		</p>
	{/if}
	{#if restored}
		<div
			class="grid gap-1 border-b border-border px-4 py-3 text-sm"
			role={restored.error ? 'alert' : 'status'}
		>
			{#if restored.error}
				<p class="text-danger">
					{t('system.restore.failed', { backup: restored.backup, error: restored.error })}
				</p>
			{:else}
				<p class="text-ok">{t('system.restore.done', { backup: restored.backup })}</p>
				{#if restored.safety_backup}
					<p class="text-fg-muted">
						{t('system.restore.safety', { backup: restored.safety_backup })}
					</p>
				{/if}
			{/if}
		</div>
	{/if}
	{#if pending && restart === null}
		<div class="grid gap-2 border-b border-border px-4 py-3 text-sm">
			<p class="text-warn">{t('system.restore.pending', { backup: pending.backup })}</p>
			<div class="flex flex-wrap gap-2">
				{#if status?.can_restart}
					<button type="button" disabled={busy} onclick={restartForPending} class={button.danger}>
						{t('system.restore.pendingRestart')}
					</button>
				{:else}
					<p class="text-fg-muted">{t('system.restore.pendingContainer')}</p>
				{/if}
				<button type="button" disabled={busy} onclick={dropPending} class={button.quiet}>
					{t('system.restore.pendingCancel')}
				</button>
			</div>
		</div>
	{/if}
	{#if problem}
		<p class="border-b border-border px-4 py-2 text-sm text-danger" role="alert">{problem}</p>
	{/if}
	{#if backups === null && !problem}
		<p class="px-4 py-6 text-fg-muted">{t('common.loading')}</p>
	{:else if backups && backups.length === 0}
		<p class="px-4 py-6 text-fg-muted">{t('system.backups.empty')}</p>
	{:else if backups}
		<RowList label={t('system.backups')}>
			{#each backups as backup (backup.name)}
				{@const asking = confirming === backup.name || restoring === backup.name}
				<li class={['grid gap-1 px-4 py-2', uploaded === backup.name && 'bg-surface-sunken']}>
					<div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
						<span class="font-medium">{reason(backup)}</span>
						<span class="text-fg-muted">
							{backup.kind === 'full'
								? t('system.backups.kind.full')
								: t('system.backups.kind.database')}
							· {formatBytes(backup.size, i18n.locale)}
							{#if backup.version}
								· {t('system.backups.version', { version: backup.version })}
							{/if}
						</span>
						<time
							class="text-fg-muted"
							datetime={backup.created_at}
							title={formatDateTime(backup.created_at, i18n.locale)}
						>
							{formatRelative(backup.created_at, i18n.locale)}
						</time>
						<span class="ml-auto flex flex-wrap gap-2">
							{#if confirming === backup.name}
								<button
									type="button"
									disabled={busy}
									onclick={() => run(() => deleteBackup(backup.name))}
									class={button.smallDanger}
								>
									{t('system.backups.deleteConfirm')}
								</button>
								<button type="button" onclick={() => (confirming = null)} class={button.smallQuiet}>
									{t('system.backups.keep')}
								</button>
							{:else if restoring === backup.name}
								<button
									type="button"
									disabled={busy || !status || restart !== null}
									onclick={() => restore(backup)}
									class={button.smallDanger}
								>
									{status?.can_restart
										? t('system.restore.confirmRestart')
										: t('system.restore.confirmLater')}
								</button>
								<button type="button" onclick={() => (restoring = null)} class={button.smallQuiet}>
									{t('system.restore.keep')}
								</button>
							{:else}
								<a
									href={backupUrl(backup.name)}
									download={backup.name}
									rel="external"
									class={button.smallSecondary}
								>
									{t('system.backups.download')}
								</a>
								<button
									type="button"
									disabled={busy || restart !== null || pending?.backup === backup.name}
									onclick={() => {
										restoring = backup.name;
										confirming = null;
									}}
									class={button.smallSecondary}
								>
									{t('system.restore')}
								</button>
								<button
									type="button"
									disabled={busy || pending?.backup === backup.name}
									onclick={() => {
										confirming = backup.name;
										restoring = null;
									}}
									class={button.smallWarn}
								>
									{t('system.backups.delete')}
								</button>
							{/if}
						</span>
					</div>
					<p class="font-mono text-xs [overflow-wrap:anywhere] text-fg-faint">{backup.name}</p>
					{#if uploaded === backup.name && !asking}
						<p class="text-xs text-ok">{t('system.backups.uploaded')}</p>
					{/if}
					{#if confirming === backup.name}
						<p class="text-xs text-warn">
							{backup.kind === 'full'
								? t('system.backups.deleteHint')
								: t('system.backups.deleteHintDatabase')}
						</p>
					{:else if restoring === backup.name}
						{@const warning = restoreWarning(backup)}
						<div class="grid gap-1 text-xs text-warn">
							{#if uploaded === backup.name}
								<p class="text-ok">{t('system.backups.uploaded')}</p>
							{/if}
							<p>
								{backup.kind === 'full'
									? t('system.restore.replaces', {
											when: when(backup),
											version: backup.version ?? '?'
										})
									: t('system.restore.replacesDatabase', { when: when(backup) })}
							</p>
							{#if warning}
								<p>{t(warning)}</p>
							{/if}
						</div>
					{/if}
				</li>
			{/each}
		</RowList>
	{/if}
	<p class="border-t border-border px-4 py-3 text-sm text-fg-muted">
		{t('system.backups.restoreHelp')}
	</p>
</Card>
