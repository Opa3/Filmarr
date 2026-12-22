<script lang="ts">
	import type { Connection, ConnectionKindInfo } from '#lib/api/connections.ts';
	import { onMount } from 'svelte';
	import ConnectionForm from './ConnectionForm.svelte';

	/**
	 * Sets up or changes the connection of one service, in a dialog on the page "Verbindungen".
	 * The form itself is `ConnectionForm`; the setup assistant shows it in the page.
	 */
	let {
		info,
		connection,
		onsaved,
		onclose
	}: {
		info: ConnectionKindInfo;
		/** `null`: a new connection. */
		connection: Connection | null;
		onsaved: (saved: Connection) => void;
		onclose: () => void;
	} = $props();

	let dialog = $state<HTMLDialogElement>();
	const id = $props.id();

	onMount(() => dialog?.showModal());
</script>

<dialog
	bind:this={dialog}
	aria-labelledby={`${id}-title`}
	{onclose}
	class="mx-auto my-auto w-[min(36rem,calc(100vw-2rem))] rounded-lg border border-border bg-surface-raised p-0 text-fg shadow-xl backdrop:bg-scrim"
>
	<ConnectionForm
		{info}
		{connection}
		titleId={`${id}-title`}
		onsaved={(saved) => {
			onsaved(saved);
			dialog?.close();
		}}
		oncancel={() => dialog?.close()}
	/>
</dialog>
