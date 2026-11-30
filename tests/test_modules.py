"""owb/modules.py: e-Sword, MySword and SWORD modules of the translation."""
import io
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from owb import modules

RECORDS = [
    {"refs": ["PSA.23.1"], "status": "ai_draft",
     "renderings": {"en": {"B": "A psalm of David. \\q The {{divine_name:LORD|Yahweh}} is my shepherd."}}},
    {"refs": ["JHN.3.16", "JHN.3.17"], "status": "ai_draft",
     "renderings": {"en": {"B": "For God loved the world. \\v 17 God did not send his Son to condemn it."}}},
]


def unzip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


def rows(db_bytes):
    with tempfile.NamedTemporaryFile(suffix=".db") as f:
        f.write(db_bytes)
        f.flush()
        db = sqlite3.connect(f.name)
        try:
            return db.execute("SELECT Book, Chapter, Verse, Scripture FROM Bible "
                              "ORDER BY Book, Chapter, Verse").fetchall()
        finally:
            db.close()


class ModulesTest(unittest.TestCase):
    def test_esword_and_mysword_hold_each_verse(self):
        for fmt, leaf in (("esword", "owb-en-b.bblx"), ("mysword", "owb-en-b.bbl.mybible")):
            name, data, m = modules.build(RECORDS, "en", "B", fmt, "CC0")
            self.assertEqual(name, f"owb-en-b-{fmt}.zip")
            files = unzip(data)
            self.assertEqual(set(files), {leaf, "README.txt", "LICENSE"})
            got = rows(files[leaf])
            self.assertEqual([r[:3] for r in got], [(19, 23, 1), (43, 3, 16), (43, 3, 17)])
            self.assertIn("The LORD is my shepherd.", got[0][3])
            self.assertEqual(got[1][3], "For God loved the world.")

    @unittest.skipUnless(shutil.which("osis2mod") and shutil.which("diatheke"), "needs osis2mod and diatheke")
    def test_sword_module_reads_back(self):
        name, data, _ = modules.build(RECORDS, "en", "B", "sword", "CC0")
        self.assertEqual(name, "owb-en-b-sword.zip")
        with tempfile.TemporaryDirectory() as tmp:
            for path, body in unzip(data).items():
                (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / path).write_bytes(body)
            out = subprocess.run(["diatheke", "-b", "OWBen", "-k", "John 3:17"], capture_output=True, text=True,
                                 env={"SWORD_PATH": tmp, "PATH": "/usr/bin:/bin"}).stdout
        self.assertIn("God did not send his Son to condemn it.", out)
