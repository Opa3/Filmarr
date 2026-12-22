<script lang="ts">
	import { getAiTask, taskDone } from '#lib/api/ai.ts';
	import { askAdvice, type Advice, type AdviceTask } from '#lib/api/advice.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import { button } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { Sparkles } from '@lucide/svelte';
	import { optionLabel } from './options.ts';

	/**
	 * "Rat der KI" on an intervention (FP-23.2, docs/ki.md): a button, and below it what the
	 * model would choose and why. It only says; the card's own buttons carry things out. The
	 * model is asked on a press of the button and never otherwise; the answer is remembered for
	 * the session so a reload does not ask (and pay) again.
	 */
	let {
		interventionId,
		options,
		onadvice
	}: {
		interventionId: number;
		/** What the intervention offers now: advice for an option that is gone is not shown. */
		options: readonly string[];
		/** The advice to follow on the card; `null`: none (yet, or not sure enough to point). */
		onadvice: (advice: Advice | null) => void;
	} = $props();

	const POLL = 2000;
	/** An old answer is about a situation that may be gone. */
	const MAX_AGE = 6 * 60 * 60 * 1000;
	const remember = $derived(`filmarr.advice.${interventionId}`);

	let task = $state<AdviceTask | null>(null);
	let failure = $state<string | null>(null);
	let following = 0;

	const running = $derived(task !== null && !taskDone(task));
	const advice = $derived<Advice | null>(
		task?.ok && task.value && options.includes(task.value.option) ? task.value : null
	);

	$effect(() => {
		onadvice(advice && advice.confidence !== 'low' ? advice : null);
	});

	/** Look at a task until it is over; only the newest one counts. */
	async function follow(id: number): Promise<void> {
		const ticket = ++following;
		for (;;) {
			let next: AdviceTask;
			try {
				next = await getAiTask<Advice>(id);
			} catch {
				if (ticket === following) sessionStorage.removeItem(remember);
				return;
			}
			if (ticket !== following) return;
			const finished = next.finished_at ? Date.parse(next.finished_at) : Date.now();
			if (taskDone(next) && Date.now() - finished > MAX_AGE) {
				sessionStorage.removeItem(remember);
				return;
			}
			task = next;
			if (taskDone(next)) return;
			await new Promise((done) => setTimeout(done, POLL));
			if (ticket !== following) return;
		}
	}

	$effect(() => {
		const key = remember;
		const id = Number(sessionStorage.getItem(key));
		task = null;
		failure = null;
		if (id > 0) void follow(id);
		return () => {
			following++;
		};
	});

	async function ask(): Promise<void> {
		failure = null;
		try {
			const queued = await askAdvice(interventionId);
			task = queued;
			sessionStorage.setItem(remember, String(queued.id));
			await follow(queued.id);
		} catch (cause) {
			failure = problemOf(cause).message ?? t('advice.failed');
		}
	}
</script>

<div class="grid max-w-3xl min-w-0 gap-2">
	{#if advice}
		<div
			class="grid gap-1 rounded-md border border-border bg-surface-sunken px-3 py-2 text-sm"
			role="status"
		>
			<p class="flex items-center gap-1.5 font-semibold">
				<Sparkles class="size-3.5 shrink-0 text-accent" aria-hidden="true" />
				{t('advice.title')}
				<span class="text-xs font-normal text-fg-muted"
					>· {t(`advice.confidence.${advice.confidence}`)}</span
				>
			</p>
			{#if advice.confidence === 'low'}
				<p class="text-fg-muted">{t('advice.unsure')}</p>
			{:else}
				<p>{t('advice.recommends', { option: t(optionLabel(advice.option)) })}</p>
			{/if}
			<p class="[overflow-wrap:anywhere] text-fg-muted">{advice.reason}</p>
		</div>
	{/if}

	{#if running}
		<p class="text-sm text-fg-muted" role="status">{t('advice.asking')}</p>
	{:else}
		{#if (task && taskDone(task) && !task.ok) || failure}
			<p class="text-sm [overflow-wrap:anywhere] text-danger" role="alert">
				{failure ?? task?.error ?? t('advice.failed')}
			</p>
		{/if}
		<span>
			<button
				type="button"
				class={[button.quiet, 'inline-flex items-center gap-1.5']}
				title={t('advice.ask.help')}
				onclick={ask}
			>
				<Sparkles class="size-3.5" aria-hidden="true" />
				{task ? t('advice.again') : t('advice.ask')}
			</button>
		</span>
	{/if}
</div>
