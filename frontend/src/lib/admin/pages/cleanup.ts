import BrushCleaning from '@lucide/svelte/icons/brush-cleaning';
import type { NavEntry } from '../pages.ts';

/** Cleanup suggestions (FP-21.1): what could go to free room. Next to "Eingriffe", because
 * here, too, a person decides one by one. */
export default {
	route: '/cleanup',
	label: 'cleanup.nav',
	icon: BrushCleaning,
	group: 'operation',
	order: 15
} satisfies NavEntry;
