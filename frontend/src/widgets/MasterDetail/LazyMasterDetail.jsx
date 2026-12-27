// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/MasterDetail/LazyMasterDetail.jsx -- T2647: the widget brings the whole record
// card with it, so it is not in the first load of a page (see components/lazyPart.jsx).
import { lazyPart } from '../../components/lazyPart';

export default lazyPart(() => import('./index.jsx'), 'masterdetail_widget');
