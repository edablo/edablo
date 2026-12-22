// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/icons.js
// Icon lookup by ID string. AUD-06: the full lucide map is loaded ASYNC via
// iconStore (dynamic import of iconLibrary.js) -- no static `import * as`
// from 'lucide-react' here, so the ~900 KB icon set stays out of the
// critical path. Lookups read the module cache; before the one-time load
// completes they return null and subscribed components re-render after load.
import { getIconLib } from './iconStore';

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

export const getIconComponent = (id) => {
  if (!id || id.startsWith('<')) return null;
  const L = getIconLib()?.namespace;
  if (!L) return null; // async lib not landed yet (one-time, app start)
  if (COMPAT[id] && L[COMPAT[id]]) return L[COMPAT[id]];
  if (L[id]) return L[id];
  const p = toPascal(id);
  return L[p] ?? null;
};

