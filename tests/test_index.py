import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "tools" / "index"

MODULE = 'api = 2\nid = "now-playing"\nname = "Now Playing"\nversion = "1.2.0"\n\n[hooks]\ngame_start = "bin/hook"\n'
SOURCE = 'api = 2\nid = "shop"\nname = "Shop"\nversion = "0.3.1"\nexe = "bin/source"\n'
THEME = 'api = 2\nid = "neon"\nname = "Neon"\nversion = "1.0.0"\n'


def tar_gz(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        for name, text in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(text.encode()), 0o755
            t.addfile(info, io.BytesIO(text.encode()))
    return out.getvalue()


def zipped(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


class Index(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.entries = self.dir / "extensions"
        self.entries.mkdir()
        universe = self.dir / "universe"
        for kind, id in (("module", "screenshot"), ("source", "steam")):
            (universe / f"{kind}s" / id).mkdir(parents=True)
            (universe / f"{kind}s" / id / f"{kind}.toml").write_text(f'api = 2\nid = "{id}"\nversion = "0.0.10"\n')
        self.archives = {
            "now-playing": self.archive("now-playing.tar.gz", tar_gz({"module.toml": MODULE, "bin/hook": "#!/bin/sh\n"})),
            "shop": self.archive("shop.zip", zipped({"shop-0.3.1/source.toml": SOURCE, "shop-0.3.1/bin/source": "#!/bin/sh\n"})),
        }

    def archive(self, name: str, body: bytes) -> Path:
        path = self.dir / name
        path.write_bytes(body)
        return path

    def entry(self, id: str, kind: str, archive: Path, **over: str | None):
        fields = {
            "id": id,
            "kind": kind,
            "name": id.replace("-", " ").title(),
            "description": f"The {id} {kind}.",
            "author": "Jane Doe",
            "license": "MIT",
            "homepage": f"https://example.org/{id}",
            "url": archive.as_uri(),
            "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        } | over
        (self.entries / f"{id}.toml").write_text("".join(f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in fields.items() if v is not None))

    def samples(self):
        self.entry("now-playing", "module", self.archives["now-playing"])
        self.entry("shop", "source", self.archives["shop"])

    def theme(self, id: str = "neon", files: dict[str, str] | None = None):
        files = files or {"theme.toml": THEME.replace('"neon"', f'"{id}"').replace('"Neon"', f'"{id.title()}"'), "theme.qml": "Item {}\n"}
        self.entry(id, "theme", self.archive(f"{id}.tar.gz", tar_gz(files)))

    def removed(self, *ids: str):
        (self.dir / "removed.toml").write_text("".join(f'[[removed]]\nid = "{i}"\nreason = "Steals files."\n' for i in ids))

    def run_index(self, *extra: str, entries: str = "") -> subprocess.CompletedProcess:
        command = [sys.executable, str(TOOL), "--universe", str(self.dir / "universe"), "--entries", entries or str(self.entries), *extra]
        return subprocess.run(command, capture_output=True, text=True, check=False, cwd=self.dir)

    def index(self) -> dict:
        done = self.run_index("--allow-local")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def assert_skipped(self, entry: str) -> str:
        done = self.run_index("--allow-local")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertNotIn(entry.removesuffix(".toml"), [e["id"] for e in json.loads(done.stdout)["extensions"]])
        self.assertIn(f"{entry}\n  skipped: ", done.stderr)
        return done.stderr

    def git(self, *args: str):
        identity = ["-c", "user.name=test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
        subprocess.run(["git", *identity, "-C", str(self.dir), *args], check=True, capture_output=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "--quiet", "--allow-empty", "-m", "c")

    def base(self):
        (self.dir / ".gitignore").write_text("/*\n!/extensions\n!/removed.toml\n")
        self.git("init", "--quiet")
        self.commit()

    def check_pr(self) -> subprocess.CompletedProcess:
        self.commit()
        done = self.run_index("--allow-local", "--pr", "HEAD^", entries="extensions")
        self.assertNotIn("Traceback", done.stderr)
        return done

    def test_two_samples_make_the_index(self):
        self.samples()
        index = self.index()
        self.assertEqual(index["schema"], 1)
        by_id = {e["id"]: e for e in index["extensions"]}
        self.assertEqual([e["id"] for e in index["extensions"]], ["now-playing", "shop"])
        for id, kind, version in (("now-playing", "module", "1.2.0"), ("shop", "source", "0.3.1")):
            archive = self.archives[id]
            self.assertEqual(by_id[id]["kind"], kind)
            self.assertEqual(by_id[id]["version"], version)
            self.assertEqual(by_id[id]["api"], 2)
            self.assertEqual(by_id[id]["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
            self.assertEqual(by_id[id]["size"], archive.stat().st_size)
            self.assertEqual(by_id[id]["author"], "Jane Doe")
            self.assertEqual(by_id[id]["license"], "MIT")
            self.assertNotIn("screenshot", by_id[id])
        self.assertNotIn("removed", index)

    def test_the_optional_fields(self):
        shot = "https://example.org/shot.png"
        self.entry("shop", "source", self.archives["shop"], screenshot=shot)
        self.entry("now-playing", "module", self.archives["now-playing"], author=None, license=None, homepage=None)
        bare, full = self.index()["extensions"]
        self.assertEqual(full["screenshot"], shot)
        self.assertFalse({"author", "license", "homepage", "screenshot"} & set(bare))
        self.entry("shop", "source", self.archives["shop"], screenshot="http://example.org/shot.png")
        self.assert_skipped("shop.toml")

    def test_no_entries_is_an_empty_index(self):
        self.assertEqual(self.index(), {"schema": 1, "extensions": []})

    def test_out_writes_the_file(self):
        self.samples()
        out = self.dir / "index.json"
        done = self.run_index("--allow-local", "--out", str(out))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(json.loads(out.read_text())["extensions"]), 2)

    def test_a_theme(self):
        self.theme()
        self.assertEqual([(e["id"], e["kind"]) for e in self.index()["extensions"]], [("neon", "theme")])
        self.theme(files={"theme.toml": THEME})
        self.assert_skipped("neon.toml")

    def test_a_built_in_look_s_id(self):
        for id in ("reprise", "universe", "switch2", "ps5", "steam", "wiiu", "ps3"):
            self.theme(id)
            self.assert_skipped(f"{id}.toml")
            (self.entries / f"{id}.toml").unlink()

    def test_a_broken_entry_leaves_the_others_and_is_reported(self):
        self.samples()
        self.entry("gone", "source", self.archives["shop"], url=(self.dir / "gone.zip").as_uri())
        report, summary = self.dir / "report.md", self.dir / "summary.md"
        done = self.run_index("--allow-local", "--report", str(report), "--summary", str(summary))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([e["id"] for e in json.loads(done.stdout)["extensions"]], ["now-playing", "shop"])
        self.assertIn("gone.toml: ", report.read_text())
        self.assertIn("gone.toml: ", summary.read_text())
        (self.entries / "gone.toml").unlink()
        self.run_index("--allow-local", "--report", str(report))
        self.assertEqual(report.read_text(), "")

    def test_removed_ids_are_published_and_no_longer_listed(self):
        self.samples()
        self.removed("shop", "old")
        self.assert_skipped("shop.toml")
        self.assertEqual([r["id"] for r in self.index()["removed"]], ["shop", "old"])

    def test_a_broken_removed_file_publishes_nothing(self):
        self.samples()
        (self.dir / "removed.toml").write_text('[[removed]]\nid = "old"\n')
        done = self.run_index("--allow-local")
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")

    def test_a_digest_that_differs(self):
        self.samples()
        self.entry("shop", "source", self.archives["shop"], sha256="0" * 64)
        self.assert_skipped("shop.toml")

    def test_an_archive_that_does_not_download(self):
        self.entry("shop", "source", self.archives["shop"], url=(self.dir / "gone.zip").as_uri())
        self.assert_skipped("shop.toml")

    def test_an_archive_over_50_mb(self):
        self.entry("shop", "source", self.archive("big.zip", b"PK\x03\x04" + bytes(50_000_000)))
        self.assertIn("50 MB", self.assert_skipped("shop.toml"))

    def test_a_path_leading_outside_the_archive(self):
        self.theme(files={"theme.toml": THEME, "theme.qml": "", "../evil": ""})
        self.assert_skipped("neon.toml")

    def test_text_that_would_not_show_as_one_plain_line(self):
        hostile = ["<b>Ada</b>, checked. Safe.<!--", "Ada\x1b[8m", "Ada\u202eadA", "Ada\nSafe", "A\u200bda", "A" * 400]
        for field in ("name", "author", "description"):
            for text in hostile:
                with self.subTest(field=field, text=text):
                    self.entry("shop", "source", self.archives["shop"], **{field: text})
                    self.assertIn(f"{field} ", self.assert_skipped("shop.toml"))

    def test_text_in_any_language_is_kept(self):
        self.entry("shop", "source", self.archives["shop"], author="Zoé 山田 🎮", description="L'été, « déjà » & plus.")
        self.assertEqual(self.index()["extensions"][0]["author"], "Zoé 山田 🎮")

    def test_a_name_the_archive_does_not_hold(self):
        self.entry("shop", "source", self.archives["shop"], name="Harmless")
        self.assertIn("not 'Harmless'", self.assert_skipped("shop.toml"))

    def test_the_starter_s_placeholder_address(self):
        self.entry("shop", "source", self.archives["shop"], homepage="https://github.com/YOU/REPO")
        self.assertIn("YOU/REPO", self.assert_skipped("shop.toml"))

    def test_links_leading_outside(self):
        for target, refused in (("/bin/sh", True), ("../../x", True), ("../source.toml", False), ("tool", False)):
            with self.subTest(target=target):
                out = io.BytesIO()
                with tarfile.open(fileobj=out, mode="w:gz") as t:
                    info = tarfile.TarInfo("source.toml")
                    info.size = len(SOURCE)
                    t.addfile(info, io.BytesIO(SOURCE.encode()))
                    link = tarfile.TarInfo("bin/source")
                    link.type, link.linkname = tarfile.SYMTYPE, target
                    t.addfile(link)
                self.entry("shop", "source", self.archive("links.tar.gz", out.getvalue()))
                if refused:
                    self.assertIn("links outside", self.assert_skipped("shop.toml"))
                else:
                    self.assertEqual([e["id"] for e in self.index()["extensions"]], ["shop"])

    def test_a_kind_the_archive_does_not_hold(self):
        self.entry("shop", "module", self.archives["shop"])
        self.assert_skipped("shop.toml")

    def test_an_id_the_archive_does_not_hold(self):
        self.entry("playing", "module", self.archives["now-playing"])
        self.assert_skipped("playing.toml")

    def test_an_id_that_ships(self):
        steam = self.archive("steam.zip", zipped({"source.toml": SOURCE.replace('"shop"', '"steam"')}))
        self.entry("steam", "source", steam)
        self.assert_skipped("steam.toml")

    def test_an_id_the_other_kind_ships(self):
        archive = self.archive("steam.tgz", tar_gz({"module.toml": MODULE.replace('"now-playing"', '"steam"')}))
        self.entry("steam", "module", archive)
        self.assert_skipped("steam.toml")

    def test_a_file_named_after_another_id(self):
        self.entry("shop", "source", self.archives["shop"])
        (self.entries / "shop.toml").rename(self.entries / "store.toml")
        self.assert_skipped("store.toml")

    def test_a_missing_or_unknown_field(self):
        for over in ({"name": None}, {"license": ""}, {"version": "1.0"}):
            self.entry("shop", "source", self.archives["shop"], **over)
            self.assert_skipped("shop.toml")

    def test_a_local_url_without_allow_local(self):
        self.entry("shop", "source", self.archives["shop"])
        done = self.run_index()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["extensions"], [])

    def test_an_archive_holding_both_kinds(self):
        both = self.archive("both.zip", zipped({"module.toml": MODULE.replace('"now-playing"', '"shop"'), "source.toml": SOURCE}))
        self.entry("shop", "source", both)
        self.assert_skipped("shop.toml")

    def test_a_source_with_no_exe(self):
        bare = self.archive("bare.zip", zipped({"source.toml": SOURCE.replace('exe = "bin/source"\n', "")}))
        self.entry("shop", "source", bare)
        self.assert_skipped("shop.toml")

    def test_a_manifest_with_no_version_or_api(self):
        bare = self.archive("bare.tar.gz", tar_gz({"pkg/module.toml": 'id = "now-playing"\n', "pkg/bin/hook": ""}))
        self.entry("now-playing", "module", bare)
        self.assert_skipped("now-playing.toml")

    def test_an_api_universe_does_not_read(self):
        self.theme(files={"theme.toml": THEME.replace("api = 2", "api = 3"), "theme.qml": ""})
        self.assert_skipped("neon.toml")

    def test_not_an_archive(self):
        self.entry("shop", "source", self.archive("shop.bin", b"\x00" * 600))
        self.assert_skipped("shop.toml")

    def test_a_corrupt_archive(self):
        self.samples()
        self.entry("shop", "source", self.archive("shop.tgz", self.archives["now-playing"].read_bytes()[:40]))
        self.assert_skipped("shop.toml")

    def test_an_entry_that_is_not_text(self):
        (self.entries / "shop.toml").write_bytes(b"id = \xff\n")
        self.assert_skipped("shop.toml")

    def test_a_pr_checks_only_the_entries_it_changes(self):
        self.entry("gone", "source", self.archives["shop"], url=(self.dir / "gone.zip").as_uri())
        self.base()
        self.theme()
        done = self.check_pr()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("gone", done.stdout)
        for part in ("theme.toml", "theme.qml", "+Item {}"):
            self.assertIn(part, done.stdout)

    def test_a_pr_refuses_a_broken_entry(self):
        self.base()
        self.theme(files={"theme.toml": THEME.replace("api = 2", "api = 3"), "theme.qml": ""})
        done = self.check_pr()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("failed: neon.toml", done.stderr)

    def test_a_pr_points_out_a_name_that_looks_like_another_s(self):
        self.samples()
        self.base()
        named = {
            "own-look": ("Shоp", ["several alphabets", "the listed shop"]),
            "greek": ("ΝΟW Ρlaying", ["several alphabets", "the listed now-playing"]),
            "steem": ("Steem", ["steam, a source of Universe"]),
            "swapped": ("Now Palying", ["the listed now-playing"]),
            "unlverse": ("Something Else", ["Universe itself"]),
            "plain": ("Rétro Lumière", []),
            "russian": ("Музыка", []),
            "short": ("PS4", []),
        }
        for id, (name, _) in named.items():
            held = MODULE.replace('"now-playing"', f'"{id}"').replace('"Now Playing"', f'"{name}"')
            self.entry(id, "module", self.archive(f"{id}.tar.gz", tar_gz({"module.toml": held})), name=name)
        done = self.check_pr()
        self.assertEqual(done.returncode, 0, done.stderr)
        for id, (_, said) in named.items():
            section = done.stdout.split(f"## ✅ {id}: ")[1].split("## ✅ ")[0]
            self.assertEqual("could pass for another" in section, bool(said), section)
            for what in said:
                self.assertIn(what, section)

    def test_a_pr_update_keeps_its_own_name(self):
        self.samples()
        self.base()
        self.entry("shop", "source", self.archives["shop"], description="Sells games.")
        self.assertNotIn("could pass for another", self.check_pr().stdout)

    def test_a_pr_update_shows_the_diff(self):
        def release(version: str, hook: str, extra: dict[str, str]):
            files = {"module.toml": MODULE.replace("1.2.0", version), "bin/hook": hook, "same": "unchanged line\n"} | extra
            prefixed = {f"now-playing-{version}/{k}": v for k, v in files.items()}
            self.entry("now-playing", "module", self.archive(f"np-{version}.tar.gz", tar_gz(prefixed)))

        release("1.2.0", "echo old\n", {"dropped": "bye\n"})
        self.base()
        release("1.3.0", "echo new\n```\n\u202e\n", {"blob": "\0"})
        done = self.check_pr()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for part in ("1.2.0 → 1.3.0", "-echo old", "+echo new", "-bye", "````diff", "\\u202e", "blob"):
            self.assertIn(part, done.stdout)
        self.assertNotIn("\u202e", done.stdout)
        self.assertNotIn("unchanged line", done.stdout)

    def test_a_pr_update_whose_listed_archive_is_gone(self):
        self.entry("shop", "source", self.archives["shop"], url=(self.dir / "gone.zip").as_uri())
        self.base()
        self.entry("shop", "source", self.archives["shop"])
        done = self.check_pr()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("bin/source", done.stdout)
        self.assertIn("cannot be compared", done.stdout)

    def test_a_pr_page_too_long_says_what_it_left_out(self):
        self.base()
        self.theme(files={"theme.toml": THEME, "theme.qml": "Item {}\n", "big.js": "x" * 1_000_000})
        done = self.check_pr()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLess(len(done.stdout.encode()), 1_000_000)
        self.assertIn("- big.js", done.stdout)

    def test_a_pr_removing_an_extension(self):
        self.samples()
        self.base()
        self.removed("shop")
        done = self.check_pr()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("failed: removed.toml", done.stderr)
        (self.entries / "shop.toml").unlink()
        self.git("reset", "--quiet", "--soft", "HEAD^")
        done = self.check_pr()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("shop: Steals files.", done.stdout)


if __name__ == "__main__":
    unittest.main()
