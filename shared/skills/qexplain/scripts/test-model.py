"""Run with the playbook Python and -I after setup. Uses only local, disposable Git repositories."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import explain_model as engine  # noqa: E402


class ModelTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.repo = self.root / "api"
        self.repo.mkdir()
        self.git("init", "-q")
        self.file = self.repo / "handler.py"
        self.file.write_text("original\nprint('</script>\\n\\t')\n", encoding="utf8")
        (self.repo / ".env").write_text("private")
        self.git("add", "handler.py", ".env")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "base")
        self.file.write_text("staged\nnext\n")
        self.git("add", "handler.py")
        self.file.write_text("dirty\nnext\n")
        self.snap = ["prior=" + str(self.repo) + "::HEAD", "new=" + str(self.repo) + "::INDEX"]
        self.row = dict(id="old", repo="prior", path="handler.py", start=1, end=1)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args])

    def model(self):
        return dict(nodes=[dict(id="handler", label="Handler", description="Dispatches messages",
                                status="changed", before=dict(label="Reader", evidence=["old"]), evidence=["now"])],
                    views=[dict(id="system", title="Request", nodes=["handler"])],
                    evidence=[self.row, dict(self.row, id="now", repo="new")])

    def test_sources(self):
        sources = engine.snapshots(self.snap + ["disk=" + str(self.repo) + "::WORKTREE"])
        for label, want in (("prior", "original"), ("new", "staged"), ("disk", "dirty")):
            self.assertEqual(engine.excerpt(dict(self.row, repo=label), sources, False, [])["text"], want)
        self.assertEqual(engine.excerpt(dict(self.row, repo="new"), sources, True, [])["text"], "staged\nnext")
        self.file.write_text('dirty\npassword = "unpublishable-value-12345"\n')
        with self.assertRaises(ValueError):
            engine.excerpt(dict(self.row, repo="disk"), sources, True, [])

    def test_rejections(self):
        sources = engine.snapshots(self.snap)
        for patch in (dict(start=0), dict(end=3), dict(path="../handler.py"), dict(path=".env"),
                      dict(path=":handler.py"), dict(text="forged"), dict(repo="unknown")):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                engine.excerpt(dict(self.row, **patch), sources, False, [])
        with self.assertRaises(ValueError):
            engine.snapshots(self.snap * 2)

    def test_flows(self):
        self.assertEqual(engine.prepare(self.model(), self.snap, False, [])["flows"], 1)
        self.assertEqual(engine.prepare(dict(self.model(), flows=2), self.snap, False, [])["flows"], 2)
        for wrong in (0, "2", True):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                engine.prepare(dict(self.model(), flows=wrong), self.snap, False, [])

    def test_places_kinds_and_ways_out(self):
        def node(key, where, **more):
            return dict(id=key, label=key, description="d", evidence=["now"], where=where, **more)

        def edge(a, b):
            return dict(id=a + "-" + b, source=a, target=b, label="gives", description="d", evidence=["now"])
        base = dict(nodes=[node("a", "App"), node("b", "Worker"), node("c", "App"), node("d", "Disk", kind="store", caption="rows")],
                    edges=[edge("a", "b"), edge("b", "c"), edge("c", "d")],
                    views=[dict(id="one", title="One", nodes=["a", "b", "c"], edges=["a-b", "b-c"]),
                           dict(id="two", title="Two", nodes=["c", "d"], edges=["c-d"])], evidence=[dict(self.row, id="now")])
        copy = lambda: json.loads(json.dumps(base))  # noqa: E731
        one, two = (v["layout"] for v in engine.prepare(copy(), self.snap, False, [])["views"])
        # The flow comes back to App, which then has a second band.
        self.assertEqual([(b["where"], b["nodes"]) for b in one["bands"]], [("App", ["a"]), ("Worker", ["b"]), ("App", ["c"])])
        for band in one["bands"]:
            for child in (c for c in one["children"] if c["id"] in band["nodes"]):
                self.assertTrue(band["x"] < child["x"] and child["x"] + child["width"] < band["x"] + band["width"])
        # Both views show c, so c itself names the other one.
        self.assertEqual(one["links"], {"c": [dict(view="two", how="to")]})
        self.assertEqual(two["links"], {"c": [dict(view="one", how="from")]})
        lost = copy()
        lost["views"][1]["edges"] = []
        with self.assertRaisesRegex(ValueError, "in no view: c-d"):
            engine.prepare(lost, self.snap, False, [])
        for wrong in (lambda m: m["nodes"][0].pop("where"), lambda m: m["nodes"][3].pop("caption"),
                      lambda m: m["nodes"][0].update(kind="box"), lambda m: m["nodes"][0].update(caption="x" * 35),
                      lambda m: [v.update(side=True) for v in m["views"]]):
            m = copy()
            wrong(m)
            with self.assertRaises(ValueError):
                engine.prepare(m, self.snap, False, [])

    def test_target_alias_and_identity(self):
        sources = engine.snapshots(self.snap)
        target = [("api/", self.repo, [sources["prior"][1], "INDEX"])]
        with self.assertRaises(ValueError):
            engine.excerpt(self.row.copy(), sources, False, ["api/handler.py"], target)
        self.assertEqual(engine.excerpt(self.row.copy(), sources, False, [], target)["diffPath"], "api/handler.py")
        for wrong in ([("", self.root, target[0][2])], [("", self.repo, ["INDEX"])]):
            self.assertNotIn("diffPath", engine.excerpt(self.row.copy(), sources, False, [], wrong))

    def test_consistency(self):
        for invalid in ("missing", "duplicate", "crossing", "unanchored", "tour"):
            m = self.model()
            if invalid == "missing":
                m["views"][0]["nodes"].append("missing")
            elif invalid == "duplicate":
                m["nodes"] *= 2
            elif invalid == "crossing":
                m["views"][0]["nodes"].append(m["nodes"].pop())
                m["views"].append(dict(id="extra", title="Other", nodes=["handler"]))
            elif invalid == "unanchored":
                m["nodes"][0]["evidence"] = []
            else:
                m["tour"] = [dict(id="one", title="Intro", text="Step", target="ghost", view="system")]
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                engine.prepare(m, self.snap, False, [])

    def test_build_and_rebuild(self):
        path = self.root / "model.json"
        self.row["end"] = 2
        path.write_text(json.dumps(self.model()))
        brief = self.root / "brief.html"
        brief.write_text('<h2 id="overview">Overview</h2><p>Request handling</p><h2 id="verified">Verified</h2><p>Checked the index and commit.</p>')
        def build(out, title="Review", status=0):
            cmd = [sys.executable, "-I", str(HERE / "build-explanation.py"), "--model", str(path),
                   "--brief", str(brief), "--title", title, "--out", str(out)]
            for spec in self.snap:
                cmd.extend(["--snapshot", spec])
            result = subprocess.run(cmd, capture_output=True)
            self.assertEqual(result.returncode, status, result.stderr)
            page = out.read_text(encoding="utf8")
            self.assertNotIn('data-part="diff"', page)
            self.assertNotIn("dirty", page.split("const QX = ")[1].split("Fixed code")[0])
            self.assertNotIn("print('</script>", page)
            return json.JSONDecoder().raw_decode(page.split("const QX = ")[1])[0]
        out = self.root / "review.html"
        first = build(out)
        self.assertEqual(first["id"], build(out)["id"])
        self.assertNotEqual(first["id"], build(self.root / "other" / out.name)["id"])
        original = out.read_bytes()
        build(out, "Unrelated", 2)
        self.assertEqual(out.read_bytes(), original)
        self.assertEqual(first["model"]["views"][0]["layout"]["children"][0]["id"], "handler")


if __name__ == "__main__":
    unittest.main()
