<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.ts';
	import { columnTotal, fraction, labelled, type Column, type Series } from './figures.ts';

	// Columns of stacked parts from one baseline (Usenet below, Torrent above). Parts are kept
	// apart by a 2px gap in the colour of the surface, never by a line around them. The highest
	// column carries its total, hover and focus show every part of a column, and the table below
	// has them all. A legend names the series; their colours come from the theme (chart-1/2).
	//
	// `side` puts the parts next to each other, for amounts that do not add up (loaded and
	// uploaded): no total, and the caller brings its own table.
	let {
		title,
		columns,
		series,
		format,
		scale,
		side = false
	}: {
		title: string;
		columns: Column[];
		series: Series[];
		format: (value: number) => string;
		/** The top of the scale for the highest column (`countTop`, `byteTop`). */
		scale: (max: number) => number;
		side?: boolean;
	} = $props();

	/** How high each column reaches: the sum of its parts, side by side the largest one. */
	const totals = $derived(
		columns.map((column) => (side ? Math.max(0, ...column.values) : columnTotal(column)))
	);
	const top = $derived(scale(Math.max(0, ...totals)));
	const highest = $derived(
		totals.reduce((best, total, index) => (total > totals[best] ? index : best), 0)
	);
	const grid = $derived(`repeat(${columns.length}, minmax(0, 1fr))`);
	let active = $state<number | null>(null);

	/** Index of the topmost part with a value: it gets the rounded end. */
	function topPart(column: Column): number {
		for (let index = column.values.length - 1; index >= 0; index -= 1) {
			if (column.values[index] > 0) return index;
		}
		return -1;
	}

	function spoken(column: Column, total: number): string {
		const parts = series.map((entry, index) => `${entry.label} ${format(column.values[index])}`);
		const all = side ? '' : `; ${t('stats.chart.total')} ${format(total)}`;
		return `${column.long}: ${parts.join(', ')}${all}`;
	}
</script>

<figure class="grid min-w-0 gap-3">
	<figcaption class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
		<span class="text-sm font-semibold">{title}</span>
		{#if series.length > 1}
			<ul
				class="flex flex-wrap gap-x-3 gap-y-1 text-xs text-fg-muted"
				aria-label={t('stats.chart.legend')}
			>
				{#each series as entry (entry.key)}
					<li class="flex items-center gap-1.5">
						<span class={['size-2.5 rounded-[2px]', entry.mark]} aria-hidden="true"></span>
						{entry.label}
					</li>
				{/each}
			</ul>
		{/if}
	</figcaption>

	{#if top === 0}
		<p class="text-sm text-fg-muted">{t('stats.chart.empty')}</p>
	{:else}
		<!-- Room above the top line for the label of the highest column. -->
		<div class="mt-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-2">
			<!-- Scale: top, middle and baseline, in muted ink. -->
			<div
				class="flex h-40 flex-col justify-between text-right text-xs text-fg-muted tabular-nums"
				aria-hidden="true"
			>
				<span class="-translate-y-1/2">{format(top)}</span>
				<span>{format(top / 2)}</span>
				<span class="translate-y-1/2">0</span>
			</div>
			<div class="relative h-40 border-t border-b border-border">
				<div class="absolute inset-x-0 top-1/2 border-t border-border" aria-hidden="true"></div>
				<div
					class="absolute inset-0 grid items-end gap-0.5"
					style:grid-template-columns={grid}
					role="list"
					aria-label={title}
				>
					{#each columns as column, index (column.key)}
						{@const total = totals[index]}
						{@const upper = topPart(column)}
						<!-- Focusable, so the keyboard gets the same tooltip as the pointer. -->
						<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
						<div
							role="listitem"
							tabindex="0"
							aria-label={spoken(column, total)}
							class="relative flex h-full items-end justify-center rounded-sm outline-offset-2 focus-visible:outline-2 focus-visible:outline-accent"
							onpointerenter={() => (active = index)}
							onpointerleave={() => (active = null)}
							onfocus={() => (active = index)}
							onblur={() => (active = null)}
						>
							{#if total > 0 && side}
								<div
									class={[
										'flex h-full w-full max-w-8 items-end justify-center gap-[2px] transition-opacity',
										active !== null && active !== index && 'opacity-60'
									]}
								>
									{#each column.values as value, part (series[part].key)}
										<span
											class={[
												'block min-w-0 flex-1 rounded-t-[4px]',
												value > 0 && 'min-h-[2px]',
												series[part].mark
											]}
											style:height={`${fraction(value, top) * 100}%`}
										></span>
									{/each}
								</div>
							{:else if total > 0}
								<div
									class={[
										'flex w-full max-w-6 flex-col-reverse gap-[2px] transition-opacity',
										active !== null && active !== index && 'opacity-60'
									]}
									style:height={`${fraction(total, top) * 100}%`}
								>
									{#each column.values as value, part (series[part].key)}
										{#if value > 0}
											<span
												class={[
													'block min-h-[2px] basis-0',
													series[part].mark,
													part === upper && 'rounded-t-[4px]'
												]}
												style:flex-grow={value}
											></span>
										{/if}
									{/each}
								</div>
							{/if}
							{#if index === highest && active === null && total > 0 && !side}
								<span
									class="pointer-events-none absolute left-1/2 -translate-x-1/2 text-xs font-medium whitespace-nowrap tabular-nums"
									style:bottom={`calc(${fraction(total, top) * 100}% + 2px)`}
									aria-hidden="true">{format(total)}</span
								>
							{/if}
							{#if active === index}
								<span
									class={[
										'pointer-events-none absolute bottom-full z-10 mb-1 grid min-w-36 gap-0.5 rounded-md border border-border bg-surface-raised px-2.5 py-1.5 text-xs whitespace-nowrap shadow-sm',
										index < 3
											? 'left-0'
											: index > columns.length - 4
												? 'right-0'
												: 'left-1/2 -translate-x-1/2'
									]}
									aria-hidden="true"
								>
									<span class="text-fg-muted">{column.long}</span>
									{#each series as entry, part (entry.key)}
										<span class="flex items-center justify-between gap-3">
											<span class="flex items-center gap-1.5 text-fg-muted">
												<span class={['h-0.5 w-3 rounded-full', entry.mark]}></span>
												{entry.label}
											</span>
											<strong class="font-semibold tabular-nums"
												>{format(column.values[part])}</strong
											>
										</span>
									{/each}
									{#if series.length > 1 && !side}
										<span class="flex justify-between gap-3 border-t border-border pt-0.5">
											<span class="text-fg-muted">{t('stats.chart.total')}</span>
											<strong class="font-semibold tabular-nums">{format(total)}</strong>
										</span>
									{/if}
								</span>
							{/if}
						</div>
					{/each}
				</div>
			</div>
			<span></span>
			<div
				class="grid gap-0.5 pt-1 text-center text-xs text-fg-muted"
				style:grid-template-columns={grid}
				aria-hidden="true"
			>
				{#each columns as column, index (column.key)}
					<!-- On small screens every third label, so they do not run into each other. -->
					<span
						class={[
							'flex justify-center whitespace-nowrap',
							!labelled(index, columns.length) && 'invisible',
							(columns.length - 1 - index) % 3 !== 0 && 'max-sm:invisible'
						]}
					>
						{column.short}
					</span>
				{/each}
			</div>
		</div>
	{/if}

	{#if !side}
		<details class="text-sm">
			<summary class="cursor-pointer text-fg-muted hover:text-fg">{t('stats.chart.table')}</summary>
			<div class="mt-2 overflow-x-auto">
				<table class="w-full max-w-xl text-left">
					<thead class="text-xs text-fg-muted">
						<tr>
							<th scope="col" class="py-1 pr-3 font-medium">{t('stats.chart.when')}</th>
							{#each series as entry (entry.key)}
								<th scope="col" class="py-1 pr-3 text-right font-medium">{entry.label}</th>
							{/each}
							{#if series.length > 1}
								<th scope="col" class="py-1 text-right font-medium">{t('stats.chart.total')}</th>
							{/if}
						</tr>
					</thead>
					<tbody class="divide-y divide-border">
						{#each columns as column, index (column.key)}
							<tr>
								<td class="py-1 pr-3">{column.long}</td>
								{#each column.values as value, part (series[part].key)}
									<td class="py-1 pr-3 text-right tabular-nums">{format(value)}</td>
								{/each}
								{#if series.length > 1}
									<td class="py-1 text-right tabular-nums">{format(totals[index])}</td>
								{/if}
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		</details>
	{/if}
</figure>
