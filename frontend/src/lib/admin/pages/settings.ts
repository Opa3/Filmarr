import Settings from '@lucide/svelte/icons/settings';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/settings',
	label: 'nav.settings',
	icon: Settings,
	group: 'management',
	order: 90
} satisfies NavEntry;
