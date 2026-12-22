<script lang="ts">
	import { problemOf } from '#lib/api/problems.ts';
	import { listLogs, type LogLevel, type LogLine } from '#lib/api/system.ts';
	import Card from '#lib/components/Card.svelte';
	import { input } from '#lib/components/classes.ts';
	import { formatDateTime } from '#lib/format.ts';
	import { i18n, t, type MessageKey } from '#lib/i18n/index.svelte.ts';

	/**
	 * The last lines of the log, newest first, from a level upwards. While "Mitlaufen" is on,
	 * new lines arrive by themselves.
	 */

	/** Lines kept on the page; older ones drop off while following. */
	const KEEP = 500;
	const levels = [
		{ value: 'ERROR', label: 'system.logs.level.error' },
		{ value: 'WARNING', label: 'system.logs.level.warning' },
		{ value: 'INFO', label: 'system.logs.level.info' },
		{ value: 'DEBUG', label: 'system.logs.level.debug' }
	] as const satisfies readonly { value: LogLevel; label: MessageKey }[];

	let level = $state<LogLevel>('INFO');
	let follow = $state(true);
	let lines = $state<LogLine[] | null>(null);
	let problem = $state<string | null>(null);

	async function load(): Promise<void> {
		try {
			lines = await listLogs({ level, limit: KEEP });
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
	}

	async function loadNewer(): Promise<void> {
		if (!lines) return load();
		try {
			const after = lines.at(-1)?.id ?? 0;
			const newer = await listLogs({ level, after, limit: KEEP });
			if (newer.length > 0) lines = [...lines, ...newer].slice(-KEEP);
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
	}

	$effect(() => {
		void level;
		lines = null;
		void load();
	});

	$effect(() => {
		if (!follow) return;
		const timer = setInterval(() => void loadNewer(), 5_000);
		return () => clearInterval(timer);
	});

	const levelTone: Record<string, string> = {
		CRITICAL: 'text-danger',
		ERROR: 'text-danger',
		WARNING: 'text-warn',
		INFO: 'text-fg-muted',
		DEBUG: 'text-fg-muted'
	};

	// Newest first: what just happened is at the top.
	const newestFirst = $derived(lines ? [...lines].reverse() : null);
</script>

<Card id="logs" title={t('system.logs')} text={t('system.logs.help')} flush>
	{#snippet actions()}
		<label class="flex items-center gap-2 text-fg-muted">
			{t('system.logs.minLevel')}
			<select bind:value={level} class={[input, 'px-2 py-1']}>
				{#each levels as choice (choice.value)}
					<option value={choice.value}>{t(choice.label)}</option>
				{/each}
			</select>
		</label>
		<label class="flex items-center gap-2 text-fg-muted">
			<input type="checkbox" bind:checked={follow} />
			{t('system.logs.follow')}
		</label>
	{/snippet}

	{#if problem && newestFirst === null}
		<p class="px-4 py-6 text-danger" role="alert">{problem}</p>
	{:else if newestFirst === null}
		<p class="px-4 py-6 text-fg-muted">{t('common.loading')}</p>
	{:else if newestFirst.length === 0}
		<p class="px-4 py-6 text-fg-muted">{t('system.logs.empty')}</p>
	{:else}
		{#if problem}
			<p class="border-b border-border px-4 py-2 text-sm text-danger" role="alert">{problem}</p>
		{/if}
		<ol class="max-h-[32rem] divide-y divide-border overflow-y-auto font-mono text-xs">
			{#each newestFirst as line (line.id)}
				<li class="grid min-w-0 gap-0.5 px-4 py-1.5">
					<div class="flex flex-wrap gap-x-3">
						<time class="text-fg-muted" datetime={line.time}>
							{formatDateTime(line.time, i18n.locale)}
						</time>
						<span class={['w-16 font-semibold', levelTone[line.level] ?? 'text-fg-muted']}>
							{line.level}
						</span>
						<span class="[overflow-wrap:anywhere] text-fg-muted">{line.logger}</span>
					</div>
					<p class="[overflow-wrap:anywhere] whitespace-pre-wrap">{line.message}</p>
					{#if line.exception}
						<details class="min-w-0">
							<summary class="cursor-pointer text-fg-muted">{t('system.logs.exception')}</summary>
							<pre class="overflow-x-auto pt-1 whitespace-pre">{line.exception}</pre>
						</details>
					{/if}
				</li>
			{/each}
		</ol>
	{/if}
</Card>
