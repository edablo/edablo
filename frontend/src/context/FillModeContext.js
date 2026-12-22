// SPDX-License-Identifier: AGPL-3.0-or-later
// context/FillModeContext.js -- T1591: a context has no business living inside a
// designer control.
//
// `FillModeCtx` was declared in widgetConfig/HeightModeControl.jsx, which imports
// the panel primitives and i18n. InterfacePage needs the PROVIDER on every page
// it renders -- reader or designer -- so that one import pulled a designer module
// into the reader's chunk for the sake of three lines of createContext. The
// control still owns the BEHAVIOUR; this file owns only the channel.
import { createContext } from 'react';

export const FillModeCtx = createContext(null);
