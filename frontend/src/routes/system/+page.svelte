<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import { getSystemStatus, type SystemStatus } from '#lib/api/system.ts';
	import Card from '#lib/components/Card.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { LiveConnections } from '#lib/connections/live.svelte.ts';
	import ServiceStates from '#lib/connections/ServiceStates.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import BackupPanel from '#lib/system/BackupPanel.svelte';
	import JobList from '#lib/system/JobList.svelte';
	import LogPanel from '#lib/system/LogPanel.svelte';
	import ScheduleList from '#lib/system/ScheduleList.svelte';
	import ServiceReports from '#lib/system/ServiceReports.svelte';
	import SetupCheck from '#lib/system/SetupCheck.svelte';
	import StatusCard from '#lib/system/StatusCard.svelte';
	import UpdatesCard from '#lib/system/UpdatesCard.svelte';

	let status = $state<SystemStatus | null>(null);
	let error = $state<ApiError | null>(null);
	/** Rises when the jobs may have changed; recurring jobs and jobs load again. */
	let jobsVersion = $state(0);
	const connections = new LiveConnections();

	$effect(() => connections.follow());

	async function load(): Promise<void> {
		try {
			status = await getSystemStatus();
			error = null;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	// Jobs come and go on their own, so the page follows: twice a minute it asks again.
	$effect(() => {
		void load();
		const timer = setInterval(() => {
			jobsVersion++;
			void load();
		}, 30_000);
		return () => clearInterval(timer);
	});
</script>

<PageHeader title={t('system.title')} />

<div class="uw-cards grid max-w-5xl grid-cols-[minmax(0,1fr)] gap-6">
	<StatusCard {status} {error} onretry={load} />

	<UpdatesCard />

	<SetupCheck />

	{#if connections.list}
		<ServiceStates connections={connections.list} detailed />
	{/if}

	<ServiceReports version={jobsVersion} />

	<Card id="jobs" title={t('system.tasks')} text={t('system.tasks.help')}>
		<ScheduleList version={jobsVersion} onrun={() => jobsVersion++} />
		<JobList version={jobsVersion} />
	</Card>

	<BackupPanel {status} onchange={load} />

	<LogPanel />
</div>
