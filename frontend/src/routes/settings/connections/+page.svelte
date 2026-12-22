<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import {
		listConnections,
		listKinds,
		type Connection,
		type ConnectionKind,
		type ConnectionKindInfo
	} from '#lib/api/connections.ts';
	import { button } from '#lib/components/classes.ts';
	import ConnectionCard from '#lib/connections/ConnectionCard.svelte';
	import { audioarr } from '#lib/connections/audioarr.ts';
	import ConnectionDialog from '#lib/connections/ConnectionDialog.svelte';
	import { dashboard } from '#lib/dashboard/section.ts';
	import { setDashboardSwitch } from '#lib/dashboard/switch.svelte.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';
	import TakeOver from '#lib/settings/TakeOver.svelte';
	import { settingsSearch } from '#lib/settings/search/section.ts';
	import { checkUpdates } from '#lib/updates/hint.svelte.ts';
	import { updates } from '#lib/updates/section.ts';
	import { resolve } from '$app/paths';

	// One card per kind of service, in the order of the catalog. The state of the connections
	// changes on its own (the check runs every two minutes), so the page asks again: every few
	// seconds while a connection waits for its first check, else every half minute.
	let kinds = $state<ConnectionKindInfo[]>([]);
	let connections = $state<Connection[]>([]);
	let loaded = $state(false);
	let error = $state<ApiError | null>(null);
	let editing = $state<ConnectionKind | null>(null);

	const byKind = $derived(new Map(connections.map((connection) => [connection.kind, connection])));
	const editingInfo = $derived(kinds.find((info) => info.kind === editing) ?? null);
	const waiting = $derived(
		connections.some((connection) => connection.enabled && connection.state === 'unknown')
	);

	async function load(): Promise<void> {
		error = null;
		try {
			[kinds, connections] = await Promise.all([listKinds(), listConnections()]);
			loaded = true;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	async function refresh(): Promise<void> {
		try {
			connections = await listConnections();
		} catch {
			// The next round tries again; the cards keep what they show.
		}
	}

	function changed(kind: ConnectionKind, connection: Connection | null): void {
		const others = connections.filter((entry) => entry.kind !== kind);
		connections = connection ? [...others, connection] : others;
	}

	$effect(() => {
		void load();
	});

	$effect(() => {
		if (!loaded) return;
		const timer = setTimeout(refresh, waiting ? 3_000 : 30_000);
		// Runs again with every new list, so each answer starts the next wait.
		void connections;
		return () => clearTimeout(timer);
	});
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
{:else if !loaded}
	<p class="text-fg-muted">{t('common.loading')}</p>
{:else}
	<p class="text-sm text-fg-muted">
		{t('connections.intro')}
		{t('setup.offer')} <a href={resolve('/setup')} class="link">{t('setup.open')}</a>
	</p>

	{#each kinds as info (info.kind)}
		<ConnectionCard
			{info}
			connection={byKind.get(info.kind) ?? null}
			onedit={() => (editing = info.kind)}
			onchanged={(connection) => changed(info.kind, connection)}
		/>
	{/each}

	<SectionForm def={audioarr} />
	<TakeOver ontaken={refresh} />
	<SectionForm def={dashboard} onsaved={(saved) => setDashboardSwitch(saved.enabled === true)} />
	<SectionForm def={settingsSearch} />
	<SectionForm def={updates} onsaved={() => void checkUpdates()} />

	{#if editingInfo}
		<ConnectionDialog
			info={editingInfo}
			connection={byKind.get(editingInfo.kind) ?? null}
			onsaved={(saved) => changed(saved.kind, saved)}
			onclose={() => (editing = null)}
		/>
	{/if}
{/if}
