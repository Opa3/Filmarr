import Server from '@lucide/svelte/icons/server';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/system',
	label: 'nav.system',
	icon: Server,
	group: 'operation',
	order: 90
} satisfies NavEntry;
