import { suggestionsSwitch } from '#lib/ai/switch.svelte.ts';
import Sparkles from '@lucide/svelte/icons/sparkles';
import type { NavEntry } from '../pages.ts';

/** Suggestions from the watch history and a sentence: in the navigation only while switched on. */
export default {
	route: '/suggestions',
	label: 'suggestions.nav',
	icon: Sparkles,
	group: 'media',
	order: 60,
	shown: () => suggestionsSwitch.on
} satisfies NavEntry;
