// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/iconLibrary.js
// AUD-06: the ONLY module that imports the full lucide-react library
// (namespace + `icons` map). Loaded EXCLUSIVELY via dynamic import() from
// iconStore.js, so Rollup emits the whole icon set as a separate async
// chunk that stays out of the initial bundle. Do NOT import this file
// statically anywhere.
import * as LucideIcons from 'lucide-react';

export const icons = LucideIcons.icons;
export const namespace = LucideIcons;
