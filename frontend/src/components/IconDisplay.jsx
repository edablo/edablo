// SPDX-License-Identifier: AGPL-3.0-or-later
// components/IconDisplay.jsx
// Renders a lucide-react icon by name string.
// AUD-06: the full `icons` map is loaded ASYNC via IconPicker/iconStore
// (dynamic import) instead of the former static `import { icons }`, which
// pulled the entire icon set (~900 KB) into the initial bundle. Module
// cache: after the one-time load at app start every render is synchronous
// (no flicker on navigation). Public API unchanged.
// Returns null for unknown / missing names -- no fallback.
import { useSyncExternalStore } from "react";
import { getIconLib, subscribeIconLib, loadIconLib } from "./IconPicker/iconStore";

/**
 * Parses a label string like "Truck Zamowienia" into { iconName, text }.
 * If the first token is a valid lucide icon name, splits it out.
 * Otherwise returns { iconName: null, text: fullLabel }.
 * Reads the async icon-map cache; before the one-time load completes it
 * returns { iconName: null, text } (subscribed components re-render after).
 */

export default function IconDisplay({ iconName, size = 16, className = "" }) {
  const lib = useSyncExternalStore(subscribeIconLib, getIconLib);
  if (!iconName || typeof iconName !== "string") return null;
  if (!lib) {
    loadIconLib();
    return (
      <span
        className={className}
        style={{ display: "inline-block", width: size, height: size, flexShrink: 0 }}
        aria-hidden="true"
      />
    );
  }
  const Icon = lib.icons[iconName];
  if (!Icon) return null;
  return <Icon size={size} className={className} />;
}
