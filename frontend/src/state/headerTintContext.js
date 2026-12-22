// SPDX-License-Identifier: AGPL-3.0-or-later
// state/headerTintContext.js — Raw Data "type X-ray" header tinting.
//
// A page-scoped, EPHEMERAL signal (never persisted) that tells table headers to
// tint themselves by Baserow field type. Only RawDataPage provides a value;
// every other table (all InterfacePage widgets) renders with the default `null`
// → HeaderRow is a complete no-op there. This is why the feature needs no prop
// threading through ViewRouter / TableWidget / TableGrid: HeaderRow reads the
// context directly, and the absence of a provider is the "off" state.
//
// Provider value (when X-ray is ON):
//   { colorFor(uidt) -> rgba string | null,   // header background tint
//     isolated: uidt string | null }          // when set, non-matching columns dim
// `null` value = X-ray off (default).
import { createContext } from 'react';

const HeaderTintContext = createContext(null);
export default HeaderTintContext;
