import hashlib,json,os,pathlib,subprocess,tempfile,unittest
import yaml
SCRIPT=pathlib.Path(__file__).resolve().with_name("security-scan-range.sh")
class TestRange(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix="m3-scan-range-")
  self.addCleanup(self.tmp.cleanup)
  self.root=pathlib.Path(self.tmp.name)
  self.env={"PATH":"/usr/bin:/bin","HOME":str(self.root),"GIT_CONFIG_NOSYSTEM":"1","GIT_CONFIG_GLOBAL":"/dev/null","GIT_AUTHOR_NAME":"Fixture","GIT_AUTHOR_EMAIL":"fixture@invalid.example","GIT_COMMITTER_NAME":"Fixture","GIT_COMMITTER_EMAIL":"fixture@invalid.example"}
  self.git("init","--quiet","--template=")
  self.git("commit","--quiet","--allow-empty","-m","base")
  self.base=self.git("rev-parse","HEAD")
  self.git("commit","--quiet","--allow-empty","-m","head")
  self.head=self.git("rev-parse","HEAD")
 def git(self,*args):
  return subprocess.check_output(["git",*args],cwd=self.root,env=self.env,text=True,timeout=20).strip()
 def plan(self,**kw):
  env={**self.env,"SCAN_EVENT":"pull_request","SCAN_BASE_PR":self.base,"SCAN_HEAD":self.head,"SCAN_FULL_HISTORY":"false",**kw}
  return subprocess.run(["bash",str(SCRIPT),"plan"],env=env,cwd=self.root,text=True,capture_output=True,timeout=20)
 def workflow(self):
  workflow=os.environ.get("CONSOLE_MCP_SECURITY_WORKFLOW")
  self.assertTrue(workflow,"Set CONSOLE_MCP_SECURITY_WORKFLOW to the reviewed consumer workflow file")
  path=pathlib.Path(workflow)
  self.assertTrue(path.is_absolute())
  text=path.read_text(encoding="utf-8")
  return text,yaml.load(text,Loader=yaml.BaseLoader)
 def test_workflow_checkout_contract(self):
  text,workflow=self.workflow()
  self.assertEqual(workflow["permissions"],{"contents":"read"})
  self.assertEqual(set(workflow["jobs"]),{"gitleaks","semgrep"})
  self.assertEqual(workflow["on"],{"workflow_call":{"inputs":{"scan_full_history":{
   "description":"Scan the full Git history with Gitleaks instead of only changed commits",
   "required":"false","type":"boolean","default":"false"}}}})
  self.assertEqual(text.count("actions/checkout@v4"),2)
  self.assertEqual(text.count("fetch-depth: 0"),2)
  self.assertEqual(text.count("persist-credentials: false"),2)
  self.assertNotIn("cache: pip",text)
  self.assertNotIn("tool/security-scan-range.sh",text)
  self.assertEqual(text.count("&canonical_range_scan"),1)
  self.assertEqual(text.count("*canonical_range_scan"),1)
  raw=SCRIPT.read_bytes()
  self.assertIn("SHA-256: "+hashlib.sha256(raw).hexdigest(),text)
  common={"SCAN_EVENT":"${{ github.event_name }}","SCAN_BASE_PR":"${{ github.event.pull_request.base.sha }}",
   "SCAN_BASE_PUSH":"${{ github.event.before }}","SCAN_HEAD":"${{ github.sha }}",
   "SCAN_FULL_HISTORY":"${{ inputs.scan_full_history }}"}
  setups={"gitleaks":{"uses":"actions/setup-go@v5","with":{"go-version":"1.24.x","cache":"false"}},
   "semgrep":{"uses":"actions/setup-python@v5","with":{"python-version":"3.12"}}}
  installs={"gitleaks":{"name":"Install Gitleaks","run":"go install github.com/gitleaks/gitleaks/v8@v8.30.1"},
   "semgrep":{"name":"Install Semgrep","run":"python -m pip install --disable-pip-version-check --no-input semgrep==1.173.0"}}
  names={"gitleaks":"Scan changed commits for secrets","semgrep":"Static security analysis"}
  for mode in ("gitleaks","semgrep"):
   self.assertEqual(workflow["jobs"][mode],{"name":mode,"runs-on":"ubuntu-latest","steps":[
    {"uses":"actions/checkout@v4","with":{"fetch-depth":"0","persist-credentials":"false"}},
    setups[mode],installs[mode],{"name":names[mode],"shell":"bash",
     "env":dict(common,SCAN_MODE=mode),"run":'set -- "$SCAN_MODE"\n'+raw.decode()}]})
 def test_published_commands_match_canonical(self):
  _,workflow=self.workflow()
  self.assertFalse((self.root/"tool/security-scan-range.sh").exists())
  fake=self.root/"fake";fake.mkdir()
  gohome=self.root/"go";(gohome/"bin").mkdir(parents=True)
  go=fake/"go"
  go.write_text('#!/bin/sh\n[ "$*" = "env GOPATH" ] || exit 91\nprintf "%s\\n" "$FIXTURE_GO_HOME"\n')
  scanner='#!/usr/bin/python3\nimport json,os,sys\nprint(json.dumps({"cwd":os.getcwd(),"args":sys.argv[1:]}))\nsys.exit(int(os.environ.get("FIXTURE_EXIT","0")))\n'
  for path,content in ((go,go.read_text()),(fake/"python",scanner),(gohome/"bin/gitleaks",scanner)):
   path.write_text(content);path.chmod(0o700)
  env=dict(self.env,PATH=str(fake)+":"+self.env["PATH"],FIXTURE_GO_HOME=str(gohome),
    SCAN_EVENT="pull_request",SCAN_BASE_PR=self.base,SCAN_HEAD=self.head,SCAN_FULL_HISTORY="false")
  cases=[
   ({},0),
   ({"SCAN_EVENT":"push","SCAN_BASE_PUSH":self.base},0),
   ({"SCAN_EVENT":"push","SCAN_BASE_PUSH":"0"*40},0),
   ({"SCAN_EVENT":"workflow_dispatch","SCAN_FULL_HISTORY":"true"},0),
   ({"SCAN_EVENT":"workflow_dispatch"},0),
   ({"SCAN_BASE_PR":"--all"},65),
   ({"SCAN_HEAD":self.base},65),
   ({"SCAN_FULL_HISTORY":"yes"},65),
   ({"FIXTURE_EXIT":"17"},17),
  ]
  for mode in ("gitleaks","semgrep"):
   block=workflow["jobs"][mode]["steps"][-1]["run"]
   for overrides,expected in cases:
    with self.subTest(mode=mode,overrides=overrides):
     selected={**env,**overrides,"SCAN_MODE":mode}
     def run(command):
      return subprocess.run(command,env=selected,cwd=self.root,text=True,capture_output=True,timeout=20)
     original=run(["bash",str(SCRIPT),mode])
     published=run(["bash","--noprofile","--norc","-e","-o","pipefail","-c",block])
     self.assertEqual(original.returncode,expected,original.stderr)
     self.assertEqual(published.returncode,expected,published.stderr)
     self.assertEqual((published.stdout,published.stderr),(original.stdout,original.stderr))
     if expected in (0,17):
      observed=json.loads(published.stdout)
      self.assertEqual(observed["cwd"],str(self.root))
      self.assertEqual(observed["args"][-1],".")
     else:self.assertEqual(published.stdout,"")
 def test_pr(self):
  q=self.plan();self.assertEqual(q.returncode,0,q.stderr);self.assertIn("BASE="+self.base,q.stdout)
 def test_initial_push(self):
  q=self.plan(SCAN_EVENT="push",SCAN_BASE_PUSH="0"*40);self.assertEqual(q.returncode,0,q.stderr);self.assertIn("BASE=\n",q.stdout)
 def test_push(self):
  q=self.plan(SCAN_EVENT="push",SCAN_BASE_PUSH=self.base);self.assertEqual(q.returncode,0,q.stderr);self.assertIn("BASE="+self.base,q.stdout)
 def test_full(self):
  q=self.plan(SCAN_EVENT="workflow_dispatch",SCAN_FULL_HISTORY="true");self.assertEqual(q.returncode,0,q.stderr);self.assertIn("FULL=true",q.stdout)
 def test_nonexistent_base(self):
  self.assertNotEqual(self.plan(SCAN_BASE_PR="a"*40).returncode,0)
 def test_invalid_base(self):
  self.assertNotEqual(self.plan(SCAN_BASE_PR="--all").returncode,0)
 def test_missing_base(self):
  self.assertNotEqual(self.plan(SCAN_BASE_PR="").returncode,0)
 def test_head_drift(self):
  self.assertNotEqual(self.plan(SCAN_HEAD=self.base).returncode,0)
 def test_invalid_full(self):
  self.assertNotEqual(self.plan(SCAN_FULL_HISTORY="yes").returncode,0)
if __name__=="__main__":unittest.main(verbosity=2)
