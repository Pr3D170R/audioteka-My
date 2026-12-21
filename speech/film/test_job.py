import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import fcntl
spec=importlib.util.spec_from_file_location('job',Path(__file__).with_name('run-film-job.py'))
job=importlib.util.module_from_spec(spec);spec.loader.exec_module(job)

class JobTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  root=Path(self.temp.name);root.mkdir(exist_ok=True)
  renderer=root/'render.py';renderer.write_text("import sys\nfrom pathlib import Path\nwith Path('calls').open('a') as f:f.write(sys.argv[1]+'\\n')\n")
  self.args=SimpleNamespace(workspace=root,model_dir=root,output=root/'output',first=500,last=501,resume=False,render_only=True,check=False,
   renderer=renderer,publisher=renderer,render_timeout=2,publish_timeout=2,attempts=1)
 def test_resume_skips_completed_chapters(self):
  job.run_job(self.args,validate=lambda args:None)
  self.args.resume=True;job.run_job(self.args,validate=lambda args:None)
  self.assertEqual((self.args.workspace/'calls').read_text(),'500\n501\n')
  self.assertEqual(json.loads((self.args.output/'job-state.json').read_text())['status'],'complete')
 def test_missing_model_records_error_without_waiting(self):
  with self.assertRaises(FileNotFoundError):job.run_job(self.args)
  self.assertEqual(json.loads((self.args.output/'job-state.json').read_text())['status'],'error')
 def test_timeout_records_error_and_terminates_child(self):
  self.args.renderer.write_text('import time\ntime.sleep(30)')
  self.args.render_timeout=.05
  with self.assertRaises(job.subprocess.TimeoutExpired):job.run_job(self.args,validate=lambda args:None)
  self.assertEqual(json.loads((self.args.output/'job-state.json').read_text())['status'],'error')
 def test_lock_rejects_second_writer(self):
  self.args.output.mkdir()
  with (self.args.output/'.job.lock').open('w') as stream:
   fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
   with self.assertRaisesRegex(RuntimeError,'уже запущено'):job.run_job(self.args,validate=lambda args:None)
 def test_pause_keeps_checkpoint(self):
  self.args.renderer.write_text("raise SystemExit(2)")
  with self.assertRaises(RuntimeError):job.run_job(self.args,validate=lambda args:None)
  self.args.renderer.write_text("print('resumed')")
  self.args.resume=True;job.run_job(self.args,validate=lambda args:None)
  self.assertEqual(json.loads((self.args.output/'job-state.json').read_text())['completed'],[500,501])
 def test_preflight_check_does_not_replace_resume_checkpoint(self):
  job.run_job(self.args,validate=lambda args:None)
  before=(self.args.output/'job-state.json').read_bytes()
  self.args.check=True;job.run_job(self.args,validate=lambda args:None)
  self.assertEqual((self.args.output/'job-state.json').read_bytes(),before)
  self.assertEqual(json.loads((self.args.output/'job-check.json').read_text())['status'],'checked')
 def test_signal_stops_child_and_can_resume(self):
  import os,signal,subprocess,sys,time
  self.args.renderer.write_text("import os,time\nfrom pathlib import Path\nPath('child.pid').write_text(str(os.getpid()))\ntime.sleep(30)")
  values={key:str(value) if isinstance(value,Path) else value for key,value in vars(self.args).items()}
  code="""import importlib.util,json,sys
from pathlib import Path
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location('job',sys.argv[1]);job=importlib.util.module_from_spec(spec);spec.loader.exec_module(job)
values=json.loads(sys.argv[2])
for key in ('workspace','model_dir','output','renderer','publisher'):values[key]=Path(values[key])
try:job.run_job(SimpleNamespace(**values),validate=lambda args:None)
except job.Paused:sys.exit(130)
"""
  process=subprocess.Popen([sys.executable,'-c',code,str(Path(job.__file__).resolve()),json.dumps(values)])
  try:
   deadline=time.monotonic()+5
   while not (self.args.workspace/'child.pid').exists() and time.monotonic()<deadline:time.sleep(.02)
   self.assertTrue((self.args.workspace/'child.pid').exists())
   pid=int((self.args.workspace/'child.pid').read_text())
   process.send_signal(signal.SIGTERM)
   self.assertEqual(process.wait(timeout=5),130)
   self.assertEqual(json.loads((self.args.output/'job-state.json').read_text())['status'],'paused')
   with self.assertRaises(ProcessLookupError):os.kill(pid,0)
   self.args.renderer.write_text("print('resume')")
   self.args.resume=True;job.run_job(self.args,validate=lambda args:None)
   self.assertEqual(json.loads((self.args.output/'job-state.json').read_text())['status'],'complete')
  finally:
   if process.poll() is None:process.kill();process.wait()
