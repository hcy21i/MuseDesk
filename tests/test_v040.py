from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from zipfile import ZipFile

from backend.store import load
from backend.workspace import Workspace, conversation_url


def bundle(text):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("repo-abc/tool/SKILL.md", text)
        archive.writestr("repo-abc/tool/guide.txt", text)
    return output.getvalue()


class Workspace040(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = Workspace(self.root)
        self.account = self.call("saveAccount", name="a", browser="edge")["accounts"][0]["id"]

    def call(self, command, **kwargs):
        reply = self.app.dispatch(command, kwargs)
        self.assertTrue(reply["ok"], reply.get("error"))
        return reply["data"]

    def test_skill_template_favorites_and_delete(self):
        item = self.call("saveSkill", name="文案", body="{{产品}} / {{ 风格 }} / {{产品}}")["skills"][0]
        source = {"name": item["name"], "skillId": item["id"]}
        self.assertEqual(self.call("skillTemplate", **source)["fields"], ["产品", "风格"])
        self.call("library", action="favorite", source=source)
        self.assertEqual(Workspace(self.root).dispatch("snapshot")["data"]["favorites"], [source])
        self.app._account_views = Mock()
        self.app._account_views.fill_skill_draft.return_value = "filled"
        with patch.object(self.app, "_open_embedded", return_value={}):
            self.call("useSkillInMuse", id=self.account, **source, values={"产品": "毛衣", "风格": "短句"})
            self.assertIn("毛衣 / 短句 / 毛衣", self.app._account_views.fill_skill_draft.call_args.args[1])
        self.app._account_views = None
        self.assertFalse(self.call("deleteSkill", id=item["id"])["favorites"])

    def test_update_restore_and_concurrent_change(self):
        with patch("backend.github_skills._download_archive", return_value=bundle("v1")) as download:
            item = self.call("importGitHubSkills", url="https://github.com/demo/repo")["skills"][0]
            sid = item["id"]
            self.assertFalse(self.call("updateSkill", id=sid)["changes"])
            download.return_value = bundle("v2")
            preview = self.call("updateSkill", id=sid)
            self.assertEqual(len(preview["changes"]), 2)
            folder = self.root / "skills" / sid
            (folder / "guide.txt").write_text("mine")
            self.assertFalse(self.app.dispatch("updateSkill", {"id": sid, "token": preview["token"]})["ok"])
            self.call("updateSkill", id=sid, token=self.call("updateSkill", id=sid)["token"])
            self.assertEqual((folder / "guide.txt").read_text(), "v2")
            previous = self.call("updateSkill", id=sid, restore=True)
            self.call("updateSkill", id=sid, restore=True, token=previous["token"])
            self.assertEqual((folder / "guide.txt").read_text(), "mine")
            self.assertEqual((folder / "SKILL.md").read_text(), "v1")

    def test_filtered_check_and_binding(self):
        data = load(self.root)
        for pid in ("one", "two"):
            data["proxies"][pid] = {"id": pid, "scheme": "http", "name": pid, "exitIp": "192.0.2.1",
                                    "host": "localhost", "port": 8080, "secret": None}
        self.app._save(data)
        with patch("backend.proxy_service.check_exit", return_value=("192.0.2.1", 80)) as check:
            self.call("checkAllProxies", ids=["two"])
            self.assertEqual(check.call_count, 1)
            self.assertEqual(check.call_args.args[0]["id"], "two")
        self.call("bindProxy", id=self.account, proxyId="one", previous=None)
        other = self.call("saveAccount", name="b", browser="edge")["accounts"][1]
        self.assertFalse(self.app.dispatch("bindProxy", {"id": other["id"], "proxyId": "two"})["ok"])
        self.assertFalse(self.app.dispatch("bindProxy", {"id": self.account, "proxyId": "two"})["ok"])
        self.assertEqual(load(self.root)["accounts"][self.account]["proxyId"], "one")
        self.call("saveUi", allowSharedExit=True)
        self.call("bindProxy", id=other["id"], proxyId="two", previous=None)
        restored = load(self.root)
        self.assertTrue(restored["allowSharedExit"])
        self.assertEqual(restored["accounts"][other["id"]]["proxyId"], "two")
        self.assertEqual(restored["accounts"][self.account]["proxyId"], "one")

    def test_file_reference_and_remove(self):
        sample = self.root / "doc.txt"
        sample.write_text("keep")
        self.app.choose_files = lambda: [sample, sample]
        items = self.call("library", action="files")["files"]
        self.assertEqual(len(items), 1)
        self.assertFalse(self.call("library", action="filesRemove", id=items[0]["id"])["files"])
        self.assertEqual(sample.read_text(), "keep")

    def test_bookmarks_handoff_and_account_removal(self):
        with self.assertRaises(ValueError):
            conversation_url("https://muse.ai.example.invalid/chat")
        page = {"title": "demo", "url": "https://muse.ai/chat/123"}
        views = SimpleNamespace(active=self.account, sessions={}, bookmark=lambda: page,
                                visit_bookmark=Mock(), fill_skill_draft=Mock(return_value="occupied"))
        self.app._account_views = views
        self.call("library", action="bookmark")
        saved = self.call("library", action="bookmark")["bookmarks"]
        self.assertEqual(len(saved), 1)
        with patch.object(self.app, "_open_embedded", return_value={}):
            self.call("openBookmark", id=saved[0]["id"])
            views.visit_bookmark.assert_called_once_with(self.account, page["url"])
            self.assertIn("selected", self.call("handoff", id=self.account, text="selected")["skillCopy"])
        self.app._account_views = None
        self.assertFalse(self.call("deleteAccount", id=self.account)["bookmarks"])
