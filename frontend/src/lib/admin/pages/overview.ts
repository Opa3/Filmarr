import LayoutDashboard from '@lucide/svelte/icons/layout-dashboard';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/',
	label: 'nav.overview',
	icon: LayoutDashboard,
	group: 'start',
	order: 10,
	readers: true
} satisfies NavEntry;
