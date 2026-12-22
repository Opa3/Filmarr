import Activity from '@lucide/svelte/icons/activity';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/activity',
	label: 'activity.nav',
	icon: Activity,
	group: 'operation',
	order: 10,
	readers: true
} satisfies NavEntry;
