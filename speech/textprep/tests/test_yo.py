import json,subprocess,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from yo import YoRestorer
from render import ReviewedYoModel,cache_key

class YoTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.yo=YoRestorer()
 def test_unambiguous_dictionary_forms_and_case(self):
  text,changes,issues=self.yo.restore('ЕЩЕ ребенок идет к елке.')
  self.assertEqual(text,'ЕЩЁ ребёнок идёт к ёлке.');self.assertEqual(len(changes),4);self.assertEqual(issues,[])
 def test_ambiguity_is_not_resolved_by_highest_frequency(self):
  text,changes,issues=self.yo.restore('Все были дома. Осел. Небо. Берет.')
  self.assertEqual(text,'Все были дома. Осел. Небо. Берет.');self.assertEqual(changes,[]);self.assertEqual(len(issues),4)
 def test_context_can_restore_yo_or_explicitly_keep_e(self):
  for target in ['Все','Всё']:
   text,changes,issues=self.yo.restore('Все было готово.',[{'start':0,'from':'Все','to':target,'reason':'Контекстная проверка'}])
   self.assertEqual(text,target+' было готово.');self.assertEqual(issues,[]);self.assertEqual(changes[0]['kind'],'context-reviewed')
 def test_unknown_word_is_left_for_review(self):
  text,changes,issues=self.yo.restore('Псевдотествер.')
  self.assertEqual(text,'Псевдотествер.');self.assertEqual(changes,[]);self.assertEqual(issues[0]['kind'],'unknown-word')
 def test_existing_yo_and_drawing_are_not_corrupted(self):
  self.assertEqual(self.yo.restore('Чертёж и ёлка.')[0],'Чертёж и ёлка.')
 def test_unknown_names_and_protected_names_are_preserved(self):
  self.assertEqual(self.yo.restore('Е Сю и Чень Го.')[0],'Е Сю и Чень Го.')
  self.assertEqual(self.yo.restore('Елка',protected=[(0,4)])[0],'Елка')
 def test_stale_or_arbitrary_decisions_are_rejected(self):
  with self.assertRaises(ValueError):self.yo.restore('Все',[{'start':0,'from':'Все','to':'Всё'}])
  with self.assertRaises(ValueError):self.yo.restore('Все',[{'start':0,'from':'Все','to':'Всэ'}])
  with self.assertRaises(ValueError):self.yo.restore('Все',[{'start':1,'from':'Все','to':'Всё'}])
 def test_legacy_model_cannot_undo_reviewed_yo_decision(self):
  class FakeModel:
   def apply_tts(self,**kwargs):return kwargs
  result=ReviewedYoModel(FakeModel()).apply_tts(text='Все могли видеть.',put_yo=True,put_accent=True)
  self.assertFalse(result['put_yo']);self.assertTrue(result['put_accent']);self.assertEqual(result['text'],'Все могли видеть.')
  self.assertNotEqual(cache_key('Все',('eugene',1),1,{'put_yo':True}),cache_key('Все',('eugene',1),1,{'put_yo':False}))
 def test_unresolved_draft_cannot_be_rendered(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'draft.json';p.write_text(json.dumps({'ready':False,'segments':[]}))
   r=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'render.py'),str(p),'--model-root',d,'--output',d,'--cache',d],capture_output=True,text=True)
   self.assertNotEqual(r.returncode,0);self.assertIn('Unresolved е/ё',r.stderr)
if __name__=='__main__':unittest.main()
