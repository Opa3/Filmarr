<script lang="ts">
	import { listInterventions, type Intervention } from '#lib/api/interventions.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import InterventionCard from './InterventionCard.svelte';
	import { isActive } from './options.ts';
	import { SCAN_POLL_MS, scanning } from './scan.ts';

	/**
	 * What waits for a person on one title, on the page of the title: the same cards as on the
	 * page "Eingriffe", without poster and name. Nothing is shown while none waits.
	 */
	let { titleId }: { titleId: number } = $props();

	let items = $state<Intervention[]>([]);
	let asked = 0;

	async function load(id: number): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await listInterventions({ titleId: id, lang: i18n.locale });
			if (ticket === asked) items = found.items;
		} catch {
			// The page of the title works without it.
		}
	}

	$effect(() => {
		const id = titleId;
		void i18n.locale;
		items = [];
		void load(id);
		return reloadOnLive(() => void load(id), {
			events: ['problem.', 'action.'],
			filter: (event) => event.title_id === id
		});
	});

	const scanRuns = $derived(scanning(items));
	$effect(() => {
		if (!scanRuns) return;
		const timer = setInterval(() => void load(titleId), SCAN_POLL_MS);
		return () => clearInterval(timer);
	});

	function changed(next: Intervention): void {
		items = isActive(next)
			? items.map((item) => (item.id === next.id ? next : item))
			: items.filter((item) => item.id !== next.id);
	}
</script>

{#if items.length > 0}
	<section class="grid min-w-0 gap-3" aria-labelledby="title-interventions">
		<h2 id="title-interventions" class="font-semibold text-warn">
			{t('interventions.block.title')}
		</h2>
		{#each items as intervention (intervention.id)}
			<InterventionCard {intervention} withTitle={false} onchange={changed} />
		{/each}
	</section>
{/if}
