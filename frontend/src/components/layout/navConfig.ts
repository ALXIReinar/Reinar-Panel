import {
  Box,
  CreditCard,
  FileCode2,
  History,
  Layers,
  LayoutDashboard,
  type LucideIcon,
  Server,
  ShieldCheck,
  Terminal,
  Users,
} from 'lucide-react';

interface NavItem {
  to: string;
  labelKey:
    | 'nav.items.overview'
    | 'nav.items.instances'
    | 'nav.items.nodes'
    | 'nav.items.templates'
    | 'nav.items.users'
    | 'nav.items.plans'
    | 'nav.items.cmdCenter'
    | 'nav.items.outbox'
    | 'nav.items.history'
    | 'nav.items.whitelist';
  icon: LucideIcon;
  end?: boolean;
}

interface NavGroup {
  id: string;
  labelKey:
    | 'nav.groups.overview'
    | 'nav.groups.infrastructure'
    | 'nav.groups.subscribers'
    | 'nav.groups.operations';
  items: NavItem[];
}

export const SIDEBAR_GROUPS: NavGroup[] = [
  {
    id: 'overview',
    labelKey: 'nav.groups.overview',
    items: [{ to: '/', labelKey: 'nav.items.overview', icon: LayoutDashboard, end: true }],
  },
  {
    id: 'infrastructure',
    labelKey: 'nav.groups.infrastructure',
    items: [
      { to: '/instances', labelKey: 'nav.items.instances', icon: Box },
      { to: '/templates', labelKey: 'nav.items.templates', icon: FileCode2 },
      { to: '/nodes', labelKey: 'nav.items.nodes', icon: Server },
    ],
  },
  {
    id: 'subscribers',
    labelKey: 'nav.groups.subscribers',
    items: [
      { to: '/users', labelKey: 'nav.items.users', icon: Users },
      { to: '/plans', labelKey: 'nav.items.plans', icon: CreditCard },
    ],
  },
  {
    id: 'operations',
    labelKey: 'nav.groups.operations',
    items: [
      { to: '/cmd-center', labelKey: 'nav.items.cmdCenter', icon: Terminal },
      { to: '/outbox', labelKey: 'nav.items.outbox', icon: Layers },
      { to: '/history', labelKey: 'nav.items.history', icon: History },
      { to: '/whitelist', labelKey: 'nav.items.whitelist', icon: ShieldCheck },
    ],
  },
];
