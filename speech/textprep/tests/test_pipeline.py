import copy,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pipeline import paragraphs,digest,prepare,spans,replace_once,speech,reviewed_spans
from render import cached_wave,cache_key

class PreparationTests(unittest.TestCase):
 def test_abbreviation_is_expanded_before_sentence_split(self):
  text,changes=speech('Доход от рекламы и т.д.',[{'id':'etc','from':'т.д.','to':'так далее'}])
  self.assertEqual(text,'Доход от рекламы и так далее.');self.assertEqual(len(changes),1)
 def test_dictionary_does_not_change_substrings_or_cascade(self):
  rules=[{'id':'a','from':'кот','to':'пёс'},{'id':'b','from':'пёс','to':'волк'}]
  self.assertEqual(replace_once('кот котёнок пёс',rules)[0],'пёс котёнок волк')
 def test_dash_in_direct_speech_is_not_an_author_aside(self):
  raw='— Терпение — залог успеха! — сказал Е Сю. — Не торопись.'
  pieces=spans(raw,['E']);self.assertEqual([x['role'] for x in pieces],['E','n','E'])
  self.assertEqual(''.join(raw[x['start']:x['end']] for x in pieces),raw)
  self.assertEqual(pieces[0]['display'],'Терпение — залог успеха!')
 def test_embedded_speech_and_changed_speaker(self):
  text='Е Сю сказал: — Привет! — Он обернулся к Чень Го. — Здравствуй!'
  pieces=spans(text,['E','C']);self.assertEqual([x['role'] for x in pieces],['n','E','n','C'])
  self.assertEqual(''.join(text[x['start']:x['end']] for x in pieces),text)
 def test_reviewed_thought_can_be_assigned_without_losing_source(self):
  text='«Я вернусь», — подумал Е Сю.';cut=text.index('»')+1
  parts=reviewed_spans(text,[{'start':0,'end':cut,'role':'E','kind':'speech'},{'start':cut,'end':len(text),'role':'n','kind':'narration'}])
  self.assertEqual([x['role'] for x in parts],['E','n']);self.assertEqual(''.join(text[x['start']:x['end']] for x in parts),text)
  with self.assertRaises(ValueError):reviewed_spans(text,[{'start':1,'end':len(text),'role':'n','kind':'narration'}])
 def test_unknown_speaker_and_unattributed_thought_are_blocked(self):
  with self.assertRaises(ValueError):spans('— Привет! — сказал он.',[])
  with self.assertRaises(ValueError):spans('— Привет! — сказал он.',['?'])
  with self.assertRaises(ValueError):spans('«Я вернусь», — подумал он.',[])
 def test_stale_review_cannot_silently_assign_wrong_voices(self):
  source='Глава 621. Тест\n— Привет!\n';row=paragraphs(source)[1]
  plan={'chapter':621,'source_sha256':digest(source),'paragraphs':{row['id']:{'speakers':['E']}}}
  prepare(source,plan,{'rules':[]})
  with self.assertRaises(ValueError):prepare(source.replace('Привет','Постой'),plan,{'rules':[]})
 def test_stable_paragraph_ids_survive_unrelated_insertions(self):
  a=paragraphs('Один.\nДва.');b=paragraphs('Новый.\nОдин.\nДва.')
  self.assertEqual([x['id'] for x in a],[x['id'] for x in b[1:]])
 def test_unreviewed_numbers_and_bad_stress_are_blocked(self):
  for text in ['Работаем 24/7.','р+ты','м+олок+о']:
   with self.assertRaises(ValueError):speech(text,[])
  self.assertEqual(speech('Оружие 50 уровня.',[])[0],'Оружие пятидесятого уровня.')
 def test_621_coverage_and_roles(self):
  folder=Path(__file__).resolve().parents[1]/'examples/621';source=(folder/'source.txt').read_text();plan=json.loads((folder/'plan.json').read_text());lex=json.loads((folder.parents[1]/'lexicon.json').read_text());data=prepare(source,plan,lex)
  self.assertEqual(data['stats']['paragraphs'],39);self.assertEqual(data['stats']['segments'],61);self.assertEqual(data['stats']['editorial_edits'],13)
  for row in data['paragraphs']:
   pieces=[x for x in data['segments'] if x['paragraph_id']==row['id']]
   self.assertEqual(''.join(row['corrected'][p['start']:p['end']] for p in pieces),row['corrected'])
  self.assertEqual([s['role'] for s in data['segments'] if s['paragraph']==38],['n','M'])
  self.assertIn('мы не можем',' '.join(s['display'] for s in data['segments']))

class CacheTests(unittest.TestCase):
 def test_reuse_and_corruption_detection(self):
  with tempfile.TemporaryDirectory() as folder:
   calls=[]
   def synth():calls.append(1);return b'\x01\x00'*8
   self.assertFalse(cached_wave(folder,'key',synth)[1]);self.assertTrue(cached_wave(folder,'key',synth)[1]);self.assertEqual(len(calls),1)
   (Path(folder)/'key.pcm').write_bytes(b'bad')
   with self.assertRaises(ValueError):cached_wave(folder,'key',synth)
 def test_equal_numeric_parameters_share_a_cache_entry(self):
  self.assertEqual(cache_key('Привет.',('eugene',1),1,{}),cache_key('Привет.',('eugene',1.0),1.0,{}))
 def test_voice_and_pronunciation_changes_invalidate_cache(self):
  original=cache_key('Привет.',('eugene',1),1,{'model':'a'})
  for key in [cache_key('Прив+ет.',('eugene',1),1,{'model':'a'}),cache_key('Привет.',('aidar',1),1,{'model':'a'}),cache_key('Привет.',('eugene',1),.97,{'model':'a'}),cache_key('Привет.',('eugene',1),1,{'model':'b'})]:self.assertNotEqual(original,key)
if __name__=='__main__':unittest.main()
