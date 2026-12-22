<script lang="ts">
	import { input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { units, type Span, type Unit } from './unwatched.ts';

	/**
	 * A span of days, weeks or months under one label, e.g. "Nicht angeschaut seit 2 Monaten".
	 * An empty number means no limit.
	 */
	let {
		label,
		value,
		onchange
	}: { label: string; value: Span | null; onchange: (value: Span | null) => void } = $props();

	/** The unit stays as chosen while the number is empty. */
	let unit = $state<Unit>('m');
	$effect.pre(() => {
		if (value) unit = value.unit;
	});
	const labelId = $props.id();
	const unitLabels = {
		d: 'unwatched.unit.d',
		w: 'unwatched.unit.w',
		m: 'unwatched.unit.m'
	} as const;

	function changeCount(text: string): void {
		const count = Math.floor(Number(text));
		onchange(text.trim() !== '' && Number.isFinite(count) && count > 0 ? { count, unit } : null);
	}

	function changeUnit(next: Unit): void {
		unit = next;
		if (value) onchange({ count: value.count, unit: next });
	}
</script>

<div class="grid gap-1.5" role="group" aria-labelledby={labelId}>
	<span id={labelId} class="text-xs font-semibold text-fg-muted">{label}</span>
	<span class="flex gap-1.5">
		<input
			type="number"
			min="1"
			max="9999"
			inputmode="numeric"
			class={[input, 'h-10 w-20']}
			value={value?.count ?? ''}
			placeholder={t('unwatched.span.any')}
			aria-label={`${label}: ${t('unwatched.span.count')}`}
			onchange={(event) => changeCount(event.currentTarget.value)}
		/>
		<select
			class={[input, 'h-10']}
			value={unit}
			aria-label={`${label}: ${t('unwatched.unit')}`}
			onchange={(event) => changeUnit(event.currentTarget.value as Unit)}
		>
			{#each units as choice (choice)}
				<option value={choice}>{t(unitLabels[choice])}</option>
			{/each}
		</select>
	</span>
</div>
