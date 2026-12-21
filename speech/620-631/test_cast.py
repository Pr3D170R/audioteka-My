"""Regression: case aliases must not change Wei Chen's timbre between chapters."""
import copy,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from run import validate_legacy_cast
class CastContinuityTests(unittest.TestCase):
 def test_wei_alias_uses_reviewed_621_profile(self):
  root=Path(__file__).parent
  canonical=json.loads((root/'621/performance.json').read_text())['voices']['w']
  plan=json.loads((root/'620/performance.json').read_text());plan['voices']['W']=canonical
  validate_legacy_cast(plan)
  wrong=copy.deepcopy(plan);wrong['voices']['W']=['aidar',1.09]
  with self.assertRaisesRegex(ValueError,'W'):validate_legacy_cast(wrong)
 def test_all_chapters_keep_the_same_reviewed_main_cast(self):
  for n in range(620,632):
   with self.subTest(chapter=n):
    plan=json.loads((Path(__file__).parent/str(n)/'performance.json').read_text())
    validate_legacy_cast(plan)
 def test_narrator_cannot_change_while_updating_a_character(self):
  plan=json.loads((Path(__file__).parent/'631/performance.json').read_text())
  validate_legacy_cast(plan);plan['voices']['n']=['eugene',1]
  with self.assertRaisesRegex(ValueError,'n'):validate_legacy_cast(plan)
if __name__=='__main__':unittest.main()
