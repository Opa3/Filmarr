import { dashboardSwitch } from '#lib/dashboard/switch.svelte.ts';
import LayoutPanelTop from '@lucide/svelte/icons/layout-panel-top';
import type { NavEntry } from '../pages.ts';

/** The shared overview of Filmarr and AudioARR: in the navigation only while it is switched on. */
export default {
	route: '/dashboard',
	label: 'dashboard.nav',
	icon: LayoutPanelTop,
	group: 'start',
	order: 20,
	shown: () => dashboardSwitch.on
} satisfies NavEntry;
