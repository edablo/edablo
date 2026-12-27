// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/icons.js
// Icon lookup by ID string. T2647: the common icons (iconCore.js) are answered at
// once; any other needs the full lucide map, which is loaded ASYNC via iconStore
// (AUD-06: never a static `import * as` from 'lucide-react' here).
import { useEffect, useSyncExternalStore } from 'react';
import { getIconLib, subscribeIconLib, needIconLib } from './iconStore';
import { ICON_CORE } from './iconCore';

const COMPAT = {
  home:'Home', grid:'Grid2X2', list:'List', layout:'Layout',
  columns:'Columns2', rows:'Rows2', sidebar:'PanelLeft',
  search:'Search', filter:'Filter', settings:'Settings',
  eye:'Eye', eye_off:'EyeOff', edit:'Pencil', info:'Info',
  bell:'Bell', bookmark:'Bookmark', star:'Star', flag:'Flag',
  tag:'Tag', map_pin:'MapPin', globe:'Globe', compass:'Compass',
  zap:'Zap', refresh:'RefreshCw', target:'Target', award:'Award',
  user:'User', users:'Users', user_plus:'UserPlus', user_check:'UserCheck',
  hard_hat:'HardHat', heart:'Heart', smile:'Smile', id_card:'IdCard',
  calendar:'Calendar', clock:'Clock', timer:'Timer', sun:'Sun', moon:'Moon',
  wrench:'Wrench', hammer:'Hammer', cpu:'Cpu', factory:'Factory',
  building:'Building', layers:'Layers', tool:'Wrench', gauge:'Gauge',
  drill:'Construction', cog:'Cog', package:'Package', archive:'Archive',
  inbox:'Inbox', truck:'Truck', warehouse:'Warehouse', boxes:'Boxes',
  file_text:'FileText', file_check:'FileCheck', clipboard:'Clipboard',
  check_sq:'CheckSquare', folder:'Folder', book:'Book', printer:'Printer',
  scan:'ScanLine', save:'Save', database:'Database', table:'Table',
  dollar:'DollarSign', euro:'Euro', wallet:'Wallet', credit:'CreditCard',
  receipt:'Receipt', coins:'Coins', bar:'BarChart2', pie:'PieChart',
  trend:'TrendingUp', trend_dn:'TrendingDown', activity:'Activity',
  mail:'Mail', msg:'MessageCircle', phone:'Phone', send:'Send',
  share:'Share2', link:'Link', car:'Car', plane:'Plane',
  navigation:'Navigation', unlock:'Unlock', lock:'Lock',
  shield:'Shield', key:'Key', cloud:'Cloud', monitor:'Monitor',
  code:'Code2', wifi:'Wifi', server:'Server', toggle:'ToggleRight',
  briefcase:'Briefcase', cart:'ShoppingCart', shopping:'ShoppingBag',
  gift:'Gift', coffee:'Coffee', music:'Music', camera:'Camera',
  image:'Image', heart_off:'HeartOff',
  // T951: legacy id still present in tenant configs. Not a lucide export and
  // it does not survive toPascal() either, so it rendered as nothing.
  chefhat:'ChefHat',
};

const toPascal = id =>
  id.split(/[-_]+/).map(w => w[0].toUpperCase() + w.slice(1)).join('');

const getIconComponent = (id) => {
  if (!id || id.startsWith('<')) return null;
  const names = [COMPAT[id], id, toPascal(id)];
  for (const from of [ICON_CORE, getIconLib()?.namespace ?? {}]) {
    const hit = names.find(n => n && Object.hasOwn(from, n));
    if (hit) return from[hit];
  }
  return null;
};

// `find(lib)` answers from what is loaded; no answer and no library yet = bring it.
function useLookup(wanted, find) {
  const lib = useSyncExternalStore(subscribeIconLib, getIconLib);
  const Icon = wanted ? find(lib) : null;
  const pending = !!wanted && !Icon && !lib;
  useEffect(() => { if (pending) needIconLib(); }, [pending]);
  return { Icon, pending };
}

/** { Icon, pending } for a stored icon id; pending = the full library is on its way. */
export const useIcon = (id) =>
  useLookup(typeof id === 'string' && id && !id.startsWith('<'), () => getIconComponent(id));

/** The same for an exact lucide name: no old short ids, no aliases (IconDisplay). */
export const useLucideIcon = (name) => useLookup(typeof name === 'string' && name, (lib) => {
  const core = Object.hasOwn(ICON_CORE, name) ? ICON_CORE[name] : null;
  return core?.displayName === name ? core : (lib?.icons[name] ?? null);
});

