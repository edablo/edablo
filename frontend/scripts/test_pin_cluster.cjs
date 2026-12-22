#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T1532: the pin-grouping threshold.
//
// This gate exists because the threshold decides whether the route map behaves
// like it did before this ticket. Below it, makeStopLayer returns the plain pins
// layer and no cluster is constructed at all -- so `shouldCluster` returning true
// one stop too early silently changes every small run, and returning false too
// late leaves the case the feature was built for unfixed.
//
// It evaluates pinClusterRules.js, which is dependency-free on purpose: the rest
// of pinCluster.js reaches for leaflet, leaflet.markercluster and two
// stylesheets, none of which load in plain node.
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const RULES = path.join(SRC, 'widgets', 'RouteMap', 'pinClusterRules.js');

let R = { pass: 0, fail: 0 };
const ok = (name, cond, detail = '') => {
  if (cond) { R.pass++; console.log('PASS  ' + name); }
  else { R.fail++; console.log('FAIL  ' + name + (detail ? '  => ' + detail : '')); }
};

// Evaluate the ES module without a bundler: strip `export` and eval.
const raw = fs.readFileSync(RULES, 'utf8');
ok('the rules module stays dependency-free', !/^\s*import\s/m.test(raw),
   'an import here makes this gate unable to load it -- that is the whole point of the split');
const src = raw.replace(/^export\s+/gm, '');
const sandbox = {};
new Function('exports', src + '\nexports.CLUSTER_FROM_DEFAULT = CLUSTER_FROM_DEFAULT; exports.shouldCluster = shouldCluster;')(sandbox);
const { CLUSTER_FROM_DEFAULT: DEF, shouldCluster } = sandbox;

ok('the default is a real day of work, not a round guess', DEF === 40, String(DEF));

// ── the boundary, both sides ──────────────────────────────────────────────────
ok('exactly at the threshold does NOT group', shouldCluster(40, 40) === false,
   'at N the map is still readable; grouping at N would change a run the designer sized deliberately');
ok('one over the threshold groups', shouldCluster(41, 40) === true);
ok('far under does not group', shouldCluster(5, 40) === false);
ok('a real service day groups', shouldCluster(100, 40) === true, 'measured usage: 50-100 stops/driver/day');

// ── off, and the difference between off and unset ─────────────────────────────
ok('0 turns grouping off entirely', shouldCluster(1000, 0) === false,
   'a designer must be able to say "never group" and have it hold at any size');
ok('a negative is off too, not a tiny threshold', shouldCluster(1000, -5) === false);
ok('UNSET is the default, not off', shouldCluster(100, undefined) === true,
   'a config that lost its value must behave like a fresh one, not silently stop grouping');
ok('...and an empty setup field is unset, not zero', shouldCluster(100, '') === true,
   'clearing the box in the panel must not mean "never group"');
ok('...and a corrupt value falls back to the default', shouldCluster(100, 'abc') === true);

// ── the type the setup field actually produces ────────────────────────────────
ok('a numeric string from the input works', shouldCluster(100, '40') === true);
ok('...and respects the boundary the same way', shouldCluster(40, '40') === false);

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
