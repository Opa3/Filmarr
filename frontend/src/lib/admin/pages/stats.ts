import ChartColumn from '@lucide/svelte/icons/chart-column';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/stats',
	label: 'stats.nav',
	icon: ChartColumn,
	group: 'operation',
	order: 20,
	readers: true
} satisfies NavEntry;
