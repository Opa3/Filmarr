import CalendarDays from '@lucide/svelte/icons/calendar-days';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/calendar',
	label: 'calendar.nav',
	icon: CalendarDays,
	group: 'media',
	order: 30,
	readers: true
} satisfies NavEntry;
