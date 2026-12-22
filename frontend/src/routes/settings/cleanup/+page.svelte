<script lang="ts">
	import { cleanupSettings } from '#lib/cleanup/settings.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';
</script>

<SectionForm def={cleanupSettings} />
