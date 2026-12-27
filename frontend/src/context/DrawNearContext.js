// SPDX-License-Identifier: AGPL-3.0-or-later
// context/DrawNearContext.js -- T2647: draw a page's widgets when they come near the screen.
//
// true = InterfaceCanvas mounts a widget once it is within a screen of the visible part.
// Only the public demos turn it on (demo/DemoRun.jsx): a phone shows three widgets of
// a page of twenty, and drawing all of them kept the page dead for two seconds. The panel
// leaves it off -- there, printing, live updates and saved table states expect every
// widget to be mounted.
import { createContext } from 'react';

export const DrawNearContext = createContext(false);
