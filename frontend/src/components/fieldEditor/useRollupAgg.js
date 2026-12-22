// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/useRollupAgg.js — T709: how a rollup is aggregated, as one
// piece of state: the preset function and, for "Join text", its separator and order.
import { useState, useCallback } from 'react';
import { JOIN_DEFAULT } from './rollupJoin';

export default function useRollupAgg() {
  const [agg, setAgg] = useState({ fn: 'sum', join: JOIN_DEFAULT });
  const setRollupFn = useCallback(fn => setAgg(a => ({ ...a, fn })), []);
  const setJoinCfg = useCallback(v => setAgg(a => ({ ...a, join: typeof v === 'function' ? v(a.join) : v })), []);
  return { rollupFn: agg.fn, setRollupFn, joinCfg: agg.join, setJoinCfg };
}
