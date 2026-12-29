#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2321: the 3D-derivative queue and cache (backend/cad_derivative.py) and the worker's
verdict handling (backend/cad_convert_worker.py), without OpenCascade.

What is pinned here is the CONTRACT the three parties rely on, not the conversion:
  * the cache key is the file's content hash, so a new version of a file misses and an
    identical upload hits;
  * ensure() routes by size and is idempotent while a job is queued;
  * a failed job is not re-queued on every view, but is after the retry window;
  * the worker ALWAYS removes the queue marker once a job has a verdict -- a marker left
    behind makes the systemd path unit restart the worker on the same file forever.
"""
import json
import os
import sys
import tempfile
import time
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(os.path.dirname(_HERE))
sys.path.insert(0, _REPO)

_TMP = tempfile.mkdtemp(prefix="cadtest-")
os.environ["EDABLO_CAD_DIR"] = _TMP              # read at import time by cad_derivative
from backend import cad_derivative as cd          # noqa: E402
from backend import cad_convert_worker as worker  # noqa: E402

SHA_A = "a" * 64
SHA_B = "b" * 64
NAME_A = f"uniqA_{SHA_A}.step"
NAME_A2 = f"otherUnique_{SHA_A}.step"     # same bytes, uploaded again
NAME_B = f"uniqA_{SHA_B}.step"            # new version of the same drawing
BIG = 50 * cd.MB


def _install_fake_toolchain():
    for d in ("py/OCP", "node/node_modules/gltfpack", "cache", "queue", "work"):
        os.makedirs(os.path.join(_TMP, d), exist_ok=True)


def _reset():
    for d in ("cache", "queue"):
        p = os.path.join(_TMP, d)
        for f in os.listdir(p):
            os.remove(os.path.join(p, f))


class KeyTest(unittest.TestCase):
    def test_key_is_the_content_hash(self):
        self.assertEqual(cd.cache_key(NAME_A), cd.cache_key(NAME_A2))
        self.assertNotEqual(cd.cache_key(NAME_A), cd.cache_key(NAME_B),
                            "a new version of a file must not reuse the old derivative")
        self.assertTrue(cd.cache_key(NAME_A).endswith(f"-v{cd.PIPELINE_VERSION}"))

    def test_name_without_a_hash_still_gets_a_stable_key(self):
        self.assertEqual(cd.cache_key("plain_name.step"), cd.cache_key("plain_name.step"))
        self.assertNotEqual(cd.cache_key("plain_name.step"), cd.cache_key("plain_name2.step"))

    def test_names_that_could_leave_the_cache_are_refused(self):
        for bad in ("../../etc/passwd", "a/b_" + SHA_A + ".step", "short", ""):
            self.assertFalse(cd.valid_name(bad), bad)
        self.assertTrue(cd.valid_name(NAME_A))

    def test_step_is_recognised_by_any_label(self):
        self.assertTrue(cd.is_step_label("Maszyna.STEP", "x_" + SHA_A + "."))
        self.assertTrue(cd.is_step_label("", "korpus.stp"))
        self.assertFalse(cd.is_step_label("rysunek.pdf", "x_" + SHA_A + "."))

    def test_deflection_follows_the_size_tiers(self):
        self.assertEqual(cd.deflection_for(cd.FINE_MAX_BYTES), cd.DEFLECTION_FINE)
        self.assertEqual(cd.deflection_for(cd.FINE_MAX_BYTES + 1), cd.DEFLECTION_COARSE)


class EnsureTest(unittest.TestCase):
    def setUp(self):
        _install_fake_toolchain()
        _reset()

    def test_without_the_toolchain_nothing_is_queued(self):
        os.rename(os.path.join(_TMP, "py"), os.path.join(_TMP, "py.off"))
        try:
            self.assertEqual(cd.ensure(NAME_A, BIG)["status"], "unavailable")
            self.assertEqual(os.listdir(cd.QUEUE_DIR), [])
        finally:
            os.rename(os.path.join(_TMP, "py.off"), os.path.join(_TMP, "py"))

    def test_small_files_are_left_to_the_browser(self):
        self.assertEqual(cd.ensure(NAME_A, cd.MIN_BYTES)["status"], "not_needed")
        self.assertEqual(os.listdir(cd.QUEUE_DIR), [])

    def test_over_the_limit_is_refused_with_the_limit(self):
        out = cd.ensure(NAME_A, cd.MAX_BYTES + 1)
        self.assertEqual(out["status"], "too_large")
        self.assertEqual(out["max_mb"], cd.MAX_BYTES // cd.MB)
        self.assertEqual(os.listdir(cd.QUEUE_DIR), [])
        self.assertEqual(cd.status(NAME_A)["status"], "too_large")

    def test_unknown_size_is_not_guessed(self):
        self.assertEqual(cd.ensure(NAME_A, None)["status"], "unknown_size")

    def test_queueing_is_idempotent_and_ordered(self):
        first = cd.ensure(NAME_A, BIG, label="A.step")
        self.assertEqual(first["status"], "queued")
        self.assertEqual(first["position"], 1)
        os.utime(cd.marker_path(NAME_A), (time.time() - 60, time.time() - 60))
        self.assertEqual(cd.ensure(NAME_B, 150 * cd.MB)["position"], 2)
        again = cd.ensure(NAME_A, BIG)
        self.assertEqual(again["status"], "queued")
        self.assertEqual(cd.queued_keys(), [cd.cache_key(NAME_A), cd.cache_key(NAME_B)])
        self.assertEqual(cd.read_state(NAME_A)["deflection"], cd.DEFLECTION_FINE)
        self.assertEqual(cd.read_state(NAME_B)["deflection"], cd.DEFLECTION_COARSE)

    def test_the_same_bytes_under_another_name_share_the_job(self):
        cd.ensure(NAME_A, BIG)
        self.assertEqual(cd.ensure(NAME_A2, BIG)["status"], "queued")
        self.assertEqual(len(cd.queued_keys()), 1)

    def test_ready_is_the_glb_on_disk(self):
        with open(cd.glb_path(NAME_A), "wb") as f:
            f.write(b"glTF")
        out = cd.ensure(NAME_A, BIG)
        self.assertEqual(out["status"], "ready")
        self.assertEqual(out["glb_bytes"], 4)
        self.assertEqual(os.listdir(cd.QUEUE_DIR), [])

    def test_failed_is_retried_only_after_the_window(self):
        cd.write_state(NAME_A, {"status": "failed", "error": "boom", "finished_at": time.time()})
        out = cd.ensure(NAME_A, BIG)
        self.assertEqual((out["status"], out["error"]), ("failed", "boom"))
        self.assertEqual(os.listdir(cd.QUEUE_DIR), [])
        cd.write_state(NAME_A, {"status": "failed", "error": "boom",
                                "finished_at": time.time() - cd.RETRY_FAILED_S - 1})
        self.assertEqual(cd.ensure(NAME_A, BIG)["status"], "queued")

    def test_a_queued_state_without_its_marker_is_queued_again(self):
        cd.ensure(NAME_A, BIG)
        os.remove(cd.marker_path(NAME_A))
        self.assertEqual(cd.status(NAME_A)["status"], "none")
        self.assertEqual(cd.ensure(NAME_A, BIG)["status"], "queued")

    def test_temp_files_in_the_queue_are_not_jobs(self):
        open(os.path.join(cd.QUEUE_DIR, "tmpab12cd.tmp"), "w").close()
        self.assertEqual(cd.queued_keys(), [])

    def test_prune_removes_only_unreferenced_derivatives(self):
        for n in (NAME_A, NAME_B):
            for p in (cd.glb_path(n), cd.state_path(n), cd.thumb_path(n)):
                open(p, "w").close()
        cd.ensure(f"queued_{'c' * 64}.step", BIG)
        self.assertEqual(cd.prune_orphans({NAME_A}, dry=True), 3)
        self.assertEqual(cd.prune_orphans({NAME_A}), 3)
        self.assertTrue(os.path.exists(cd.glb_path(NAME_A)))
        self.assertFalse(os.path.exists(cd.glb_path(NAME_B)))
        self.assertEqual(len(cd.queued_keys()), 1, "a queued job must survive the prune")


class WorkerVerdictTest(unittest.TestCase):
    """run_one with the conversion itself replaced: what happens AROUND it."""

    def setUp(self):
        _install_fake_toolchain()
        _reset()
        self._convert = worker.convert

    def tearDown(self):
        worker.convert = self._convert

    def _queue(self, name=NAME_A):
        cd.ensure(name, BIG, label="A.step")
        return cd.cache_key(name)

    def test_success_publishes_state_and_clears_the_marker(self):
        def ok(name, state):
            open(cd.glb_path(name), "wb").close()
            state.update(status="ready", total_s=1.0, glb_bytes=0, deflection=0.1, peak_rss_mb=1)
            return state
        worker.convert = ok
        worker.run_one(self._queue())
        self.assertEqual(cd.queued_keys(), [])
        self.assertEqual(cd.status(NAME_A)["status"], "ready")
        self.assertEqual(cd.read_state(NAME_A)["attempts"], 1)

    def test_a_job_error_is_recorded_and_the_marker_removed(self):
        def boom(name, state):
            raise worker.JobError("conversion ran out of memory")
        worker.convert = boom
        worker.run_one(self._queue())
        self.assertEqual(cd.queued_keys(), [], "a failed job left in the queue restarts the worker forever")
        st = cd.status(NAME_A)
        self.assertEqual((st["status"], st["error"]), ("failed", "conversion ran out of memory"))

    def test_an_unexpected_exception_still_releases_the_queue(self):
        def crash(name, state):
            raise ValueError("surprise")
        worker.convert = crash
        worker.run_one(self._queue())
        self.assertEqual(cd.queued_keys(), [])
        self.assertEqual(cd.status(NAME_A)["status"], "failed")

    def test_a_job_interrupted_twice_is_failed_not_retried(self):
        key = self._queue()
        st = cd.read_state(NAME_A)
        st.update(status="running", attempts=2)
        cd.write_state(NAME_A, st)
        called = []
        worker.convert = lambda n, s: called.append(n) or s
        worker.run_one(key)
        self.assertEqual(called, [], "must not convert a file that already killed the worker twice")
        self.assertEqual(cd.queued_keys(), [])
        self.assertIn("interrupted twice", cd.status(NAME_A)["error"])

    def test_the_download_waits_for_a_starting_file_server(self):
        """T2531: after a reboot the worker is up before Baserow; a 502 there blocked the model for a day."""
        from urllib.error import HTTPError, URLError
        real, nap, wait = worker._download, worker.time.sleep, worker.SOURCE_WAIT_S
        answers = [HTTPError("u", 502, "Bad Gateway", {}, None), URLError("refused"), 7]
        gone = HTTPError("u", 404, "Not Found", {}, None)

        def fake(name, dest):
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
        try:
            worker._download, worker.time.sleep = fake, lambda s: None
            self.assertEqual(worker._download_when_up(NAME_A, "x"), 7)
            answers[:] = [gone, 7]
            with self.assertRaises(HTTPError):
                worker._download_when_up(NAME_A, "x")
            self.assertEqual(answers, [7], "a missing file must not be asked for again")
            worker.SOURCE_WAIT_S = 0
            answers[:] = [URLError("refused")]
            with self.assertRaises(worker.JobError):
                worker._download_when_up(NAME_A, "x")
        finally:
            worker._download, worker.time.sleep, worker.SOURCE_WAIT_S = real, nap, wait

    def test_a_malformed_marker_is_dropped(self):
        key = "f" * 32 + f"-v{cd.PIPELINE_VERSION}"
        with open(os.path.join(cd.QUEUE_DIR, key), "w") as f:
            json.dump({"name": "../../etc/passwd"}, f)
        worker.run_one(key)
        self.assertEqual(cd.queued_keys(), [])


@unittest.skipUnless(os.path.exists("/proc/self/oom_score_adj"), "Linux only")
class OomOrderTest(unittest.TestCase):
    """T2712: the programs that need the memory go first, the worker keeps its own score."""

    def test_children_start_with_the_raised_score(self):
        def own():
            with open("/proc/self/oom_score_adj") as f:
                return f.read().strip()

        fake = os.path.join(_TMP, "fake_tool.py")
        with open(fake, "w") as f:                    # writes its score into its output file
            f.write("import sys\n"
                    "a = sys.argv\n"
                    "out = a[a.index('-o') + 1] if '-o' in a else a[2]\n"
                    "open(out, 'w').write(open('/proc/self/oom_score_adj').read().strip())\n")
        names = ("PYTHON_BIN", "NODE_BIN", "CONVERTER", "GLTFPACK", "THUMB_RENDERER")
        real = {n: getattr(worker, n) for n in names}
        before = own()
        try:
            worker.PYTHON_BIN = worker.NODE_BIN = sys.executable
            worker.CONVERTER = worker.GLTFPACK = worker.THUMB_RENDERER = fake
            out = {s: os.path.join(_TMP, "score_" + s) for s in ("converter", "gltfpack", "thumbnail")}
            worker._run_converter("in.step", out["converter"], 0.1, 0.5, lambda s: None)
            worker._run_gltfpack("raw.glb", out["gltfpack"])
            self.assertTrue(worker._render_thumb("out.glb", out["thumbnail"]))
            for step, path in out.items():
                with open(path) as f:
                    self.assertEqual(f.read(), "1000", step)
            self.assertEqual(own(), before, "the worker itself must not become the first to go")
        finally:
            for n, v in real.items():
                setattr(worker, n, v)


if __name__ == "__main__":
    unittest.main()
