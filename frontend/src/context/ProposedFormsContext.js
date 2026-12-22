// SPDX-License-Identifier: AGPL-3.0-or-later
// context/ProposedFormsContext.js -- T2494: the record forms an AI proposal is going to save, for the preview of its page.
//
// A proposal that brings a page together with its form was previewed as "This form was deleted": the form is
// read from the server, and there it does not exist until Apply. The review page hands the proposed lists down
// here ({ [tableId]: forms[] }); RecordFormModal takes them before the stored ones. null = not a preview.
import { createContext } from 'react';

export const ProposedFormsContext = createContext(null);
