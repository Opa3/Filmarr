<script lang="ts">
	import AiUsage from '#lib/ai/AiUsage.svelte';
	import { adviceSettings } from '#lib/ai/adviceSettings.ts';
	import { aiSettings } from '#lib/ai/settings.ts';
	import { setAdviceSwitch, setSuggestionsSwitch } from '#lib/ai/switch.svelte.ts';
	import { suggestionsSettings } from '#lib/ai/suggestionsSettings.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';

	/** Rises with every save: the card below reads the limits again. */
	let saves = $state(0);
</script>

<SectionForm def={aiSettings} onsaved={() => (saves += 1)} />

<SectionForm
	def={suggestionsSettings}
	onsaved={(saved) => setSuggestionsSwitch(saved.enabled === true)}
/>

<SectionForm def={adviceSettings} onsaved={(saved) => setAdviceSwitch(saved.enabled === true)} />

<AiUsage version={saves} />
