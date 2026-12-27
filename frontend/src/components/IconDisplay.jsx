// SPDX-License-Identifier: AGPL-3.0-or-later
// components/IconDisplay.jsx
// Renders a lucide-react icon by name string.
// The common icons are there at once (IconPicker/iconCore.js, T2647); for any other
// the full map is loaded ASYNC (AUD-06) and a placeholder of the same size stands in.
// Returns null for unknown / missing names -- no fallback.
import { useLucideIcon } from "./IconPicker/icons";

/**
 * Parses a label string like "Truck Zamowienia" into { iconName, text }.
 * If the first token is a valid lucide icon name, splits it out.
 * Otherwise returns { iconName: null, text: fullLabel }.
 * Reads the async icon-map cache; before the one-time load completes it
 * returns { iconName: null, text } (subscribed components re-render after).
 */

export default function IconDisplay({ iconName, size = 16, className = "" }) {
  const { Icon, pending } = useLucideIcon(iconName);
  if (!iconName || typeof iconName !== "string") return null;
  if (pending) {
    return (
      <span
        className={className}
        style={{ display: "inline-block", width: size, height: size, flexShrink: 0 }}
        aria-hidden="true"
      />
    );
  }
  if (!Icon) return null;
  return <Icon size={size} className={className} />;
}
