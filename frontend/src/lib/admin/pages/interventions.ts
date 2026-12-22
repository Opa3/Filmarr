import Hand from '@lucide/svelte/icons/hand';
import { interventionCount } from '#lib/interventions/count.svelte.ts';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/problems',
	label: 'interventions.nav',
	icon: Hand,
	group: 'operation',
	order: 5,
	readers: true,
	badge: interventionCount
} satisfies NavEntry;
