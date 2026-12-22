import json, sqlite3, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'engine')); sys.path.insert(0,str(ROOT))
import profile_build as build
class ReviewsTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name)
        self.db=sqlite3.connect(self.root/'archive.sqlite'); self.db.row_factory=sqlite3.Row; self.addCleanup(self.db.close)
        self.db.executescript('''CREATE TABLE chats(id TEXT PRIMARY KEY,title TEXT,private INTEGER);
        CREATE TABLE history_registry(chat_id TEXT,origin TEXT,source TEXT,project TEXT,family TEXT);
        CREATE TABLE messages(chat_id TEXT,node TEXT,text TEXT,role TEXT,created REAL,branch_position INTEGER);
        CREATE TABLE identity_review(chat_id TEXT);''')
        for name in ('harbor','orchard'):
            self.db.execute('INSERT INTO chats VALUES (?,?,0)',(name,name)); self.db.execute('INSERT INTO history_registry VALUES (?,?,?,?,?)',(name,'chatgpt','synthetic',name,name))
        rows=[('harbor','h1','For Harbor I decided to use blue covers. Wait for a signed proof before printing.','user',1735689600,0),('harbor','h2','The rehearsal passed. I recommend printing now.','assistant',1735776000,1),('harbor','h3','Correction for Harbor. Use amber covers instead. The rehearsal passed but the real print failed. Wait for a signed proof.','user',1735862400,2),('orchard','o1','For Orchard I approved green labels after the real proof passed.','user',1736035200,0)]
        self.db.executemany('INSERT INTO messages VALUES (?,?,?,?,?,?)',rows); self.db.commit()
        self.spec=json.loads((ROOT/'examples'/'reviews.json').read_text(encoding='utf8')); self.spec['bindings']=build.snapshot(self.db)
    def test_empty(self):
        self.assertEqual(len(build.compile_profiles(self.db,self.root,{})),6)
        import experience_profile,evolution_profile,advice_history,project_focus,development_profile
        for module in (experience_profile,evolution_profile,advice_history,project_focus): self.assertIsNotNone(module.read(self.db), module.__name__)
        self.assertIsNotNone(development_profile.read_book(self.db))
    def test_review(self):
        build.compile_profiles(self.db,self.root,self.spec)
        import advice_history,project_focus,experience_profile
        self.assertEqual(len(advice_history.read(self.db)['cases']),1)
        self.assertEqual(len(project_focus.read(self.db)['projects']),1)
        self.assertEqual(len(experience_profile.read(self.db)['cards']),2)
        with self.assertRaises(ValueError): build.compile_profiles(self.db,self.root,self.spec)
    def test_reject_invalid(self):
        for bad in ('quote','status','bindings'):
            spec=json.loads(json.dumps(self.spec))
            if bad=='quote': spec['events']['harbor_choice']['quote']='fabricated'
            elif bad=='status': spec['events']['harbor_choice']['status']='withdrawn'
            else: spec['bindings']['decision']='wrong'
            with self.subTest(bad=bad), self.assertRaises(ValueError): build.compile_profiles(self.db,self.root,spec)
            self.assertFalse((self.root/'advice-history-v1.json').exists())
    def test_changed_or_withheld_original(self):
        self.db.execute("UPDATE messages SET text=text || ' Revised.' WHERE node='h3'")
        self.db.commit()
        with self.assertRaises(ValueError): build.compile_profiles(self.db,self.root,self.spec)
        self.db.execute("UPDATE messages SET text=substr(text,1,length(text)-9) WHERE node='h3'")
        self.db.execute("INSERT INTO identity_review VALUES ('harbor')")
        self.db.commit()
        self.spec['bindings']=build.snapshot(self.db)
        with self.assertRaises(ValueError): build.compile_profiles(self.db,self.root,self.spec)
        self.assertFalse((self.root/'advice-history-v1.json').exists())
if __name__=='__main__': unittest.main()
