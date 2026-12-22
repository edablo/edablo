// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_assistant_session.cjs
 * T2111 -- when the assistant panel starts a NEW conversation by itself and when
 * it suggests one. Runs the real helpers from assistantState.js.
 * Run:  node frontend/scripts/test_assistant_session.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const FAILS = [];
function check(name, cond) { console.log((cond ? 'PASS ' : 'FAIL ') + name); if (!cond) FAILS.push(name); }

const st = loadModule(path.join(SRC, 'components/assistant/assistantState.js'));
const now = 1_000_000_000_000;
check('29 min is not a break', st.idleExpired(String(now - 29 * 60000), now) === false);
check('31 min is a break', st.idleExpired(String(now - 31 * 60000), now) === true);
check('no stored time is not a break', st.idleExpired(null, now) === false);
check('garbage time is not a break', st.idleExpired('abc', now) === false);
const u = { role: 'user', text: 'q' }, a = { role: 'assistant', text: 'a' };
check('3 questions: no hint', st.suggestNewTopic([u, a, u, a, u, a]) === false);
check('4 questions: hint', st.suggestNewTopic([u, a, u, a, u, a, u, a]) === true);
check('empty: no hint', st.suggestNewTopic([]) === false);
if (FAILS.length) { console.log('\n' + FAILS.length + ' FAILED'); process.exit(1); }
console.log('\nAll passed');
