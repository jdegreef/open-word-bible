"""Round three's "Easier to use" changes that reach the API: a meaning
flag's fix is a meaning-change request that joins the flag (staff/fixes.py),
a wording fix joins only a flag in its own layer, Plan gives Assign a
range, and Releases names its links and counts (staff/plan.py,
releases.py)."""
from unittest import mock

from backend_tests.test_admin import K, AdminTestCase, account, client_for, sentence
from translation.models import Decision, Sentence

ISSUE = {"number": 31, "html_url": "https://github.com/x/y/issues/31"}


class FixFromFlagTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        sentence("JHN.1.1.s1", ("en", "fr"))
        self.scholar = client_for(account("grc@example.org", (K.SCHOLAR_REVIEWER, "grc")))
        self.french = client_for(account("fr@example.org", (K.LANGUAGE_REVIEWER, "fr")))
        self.editor = client_for(account("ed@example.org", (K.EDITOR,)))
        Decision.objects.create(sentence=Sentence.objects.get(record_id="JHN.1.1.s1"), key="d1", layer="meaning",
                                category="sense", order=0, choice="Word", alternatives=[], reason="r", levels=["B"])

    def flag(self, client, layer):
        return client.post("/api/admin/review/JHN.1.1.s1/", {"layer": layer, "action": "flag", "note": "Wrong"},
                           format="json").json()["event"]["id"]

    def test_a_meaning_change_filed_from_a_meaning_flag_joins_it(self):   # 35
        flag = self.flag(self.scholar, "grc")
        with mock.patch("staff.github.call", return_value=ISSUE), self.settings(OWB_GITHUB_TOKEN="t"):
            r = self.editor.post("/api/admin/fixes/meaning/", {"record": "JHN.1.1.s1", "decision": "d1",
                                                              "change": "Reason", "flag": flag}, format="json")
        self.assertEqual(r.status_code, 201)
        f = self.editor.get("/api/admin/review/flags/").json()["flags"][0]
        self.assertEqual((f["id"], f["outcome"], f["thread"][0]["fix_issue"]), (flag, "fix", 31))

    def test_a_wording_fix_joins_only_a_flag_in_its_own_layer(self):   # 35
        meaning = self.flag(self.scholar, "grc")
        with mock.patch("staff.github.call", return_value=ISSUE), self.settings(OWB_GITHUB_TOKEN="t"):
            r = self.editor.post("/api/admin/fixes/", {"record": "JHN.1.1.s1", "verse": "JHN.1.1", "language": "fr",
                                                       "levels": ["B"], "change": "la Parole", "flag": meaning},
                                 format="json")
        self.assertEqual(r.status_code, 201)
        f = self.editor.get("/api/admin/review/flags/").json()["flags"][0]
        self.assertEqual((f["outcome"], f["thread"]), ("open", []))


class PlanAndReleasesTest(AdminTestCase):
    def setUp(self):
        super().setUp()
        for rid in ("ROM.2.1.s1", "ROM.3.1.s1", "ROM.5.1.s1", "JHN.1.1.s1"):
            sentence(rid, ("en", "fr"))
        self.scholar = client_for(account("grc@example.org", (K.SCHOLAR_REVIEWER, "grc")))

    def test_plan_gives_assign_a_range_only_for_one_run_of_chapters(self):   # 34
        d = self.admin.get("/api/admin/plan/?lang=fr").json()
        books = {b["code"]: b for b in d["unassigned"]}
        self.assertEqual((books["JHN"]["first"], books["JHN"]["last"]), (1, 1))
        rom = books["ROM"]
        self.assertEqual((rom["chapters"], rom["first"], rom["last"]), ("2–3, 5", None, None))

    def test_release_readiness_links_the_meaning_flags_layer(self):   # 38
        self.scholar.post("/api/admin/review/JHN.1.1.s1/", {"layer": "grc", "action": "flag", "note": "x"},
                          format="json")
        with mock.patch("staff.releases._ci_status", return_value={"sha": "abc1234", "checks": []}):
            checks = {c["key"]: c for c in self.admin.get("/api/admin/releases/?lang=fr").json()["readiness"]}
        self.assertEqual((checks["meaning_flags"]["count"], checks["meaning_flags"]["href"]), (1, "#flags?layer=grc"))
        self.assertEqual(checks["changed"]["label"], "Approvals made before a wording change")
