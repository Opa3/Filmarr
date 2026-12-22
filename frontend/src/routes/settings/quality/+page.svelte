<script lang="ts">
	import QualityStatus from '#lib/quality/QualityStatus.svelte';
	import { qualitySettings } from '#lib/quality/settings.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';

	/** Rises with every save: the card below looks at the services again. */
	let saves = $state(0);
</script>

<SectionForm def={qualitySettings} onsaved={() => (saves += 1)} />

<QualityStatus version={saves} />
