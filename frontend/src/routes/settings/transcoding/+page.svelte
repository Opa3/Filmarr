<script lang="ts">
	import SectionForm from '#lib/settings/SectionForm.svelte';
	import { transcodingSettings } from '#lib/transcoding/settings.ts';
	import { setTranscodingSwitch } from '#lib/transcoding/switch.svelte.ts';
</script>

<SectionForm
	def={transcodingSettings}
	onsaved={(saved) => setTranscodingSwitch(saved.enabled === true)}
/>
