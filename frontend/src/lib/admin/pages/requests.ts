import Inbox from '@lucide/svelte/icons/inbox';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/requests',
	label: 'requests.nav',
	icon: Inbox,
	group: 'media',
	order: 10,
	readers: true
} satisfies NavEntry;
