import copy,json,sys,tempfile,unittest,xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from performance import template,validate,compile_ssml,cache_payload,split_units
from studio import synthesize,assemble


def prepared():
    return {'ready':True,'yo':{'checked':True},'segments':[
        {'id':'heading','paragraph':0,'role':'n','display':'Глава','tts':'Глава первая. Встреча.'},
        {'id':'speech','paragraph':1,'role':'E','display':'Важна эффективность.','tts':'Важна эффект+ивность.'},
        {'id':'aside','paragraph':1,'role':'n','display':'ответил он.','tts':'ответил он.'}]}


def reviewed(data):
    plan=template(data)
    for note in plan['segments'].values():note.update(reviewed=True,intent='Объяснить спокойно')
    return plan


class PerformanceTests(unittest.TestCase):
    def test_complete_631_example_is_reproducible(self):
        from pipeline import prepare
        folder=Path(__file__).resolve().parents[1]/'examples/631'
        data=json.loads((folder/'prepared.json').read_text())
        rebuilt=prepare((folder/'source.txt').read_text(),json.loads((folder/'plan.json').read_text()),json.loads((folder/'lexicon.json').read_text()))
        self.assertEqual(data,rebuilt)
        validate(data,json.loads((folder/'performance.json').read_text()))

    def test_nonverbal_ellipsis_is_silence_without_loading_model(self):
        from native_synth import NativeSynth
        engine=NativeSynth('/missing-model')
        raw=engine.generate('<speak>...</speak>','eugene')
        self.assertEqual(raw,bytes(12000))
        self.assertIsNone(engine.model)

    def test_template_blocks_until_reviewed(self):
        data=prepared();plan=template(data)
        with self.assertRaises(ValueError):validate(data,plan)
        plan=reviewed(data);validate(data,plan)
        plan['voices']['E']=None
        with self.assertRaises(ValueError):validate(data,plan)

    def test_stale_plan_and_missing_segments_are_rejected(self):
        data=prepared();plan=reviewed(data);data['segments'][1]['tts']='Другая реплика.'
        with self.assertRaises(ValueError):validate(data,plan)
        data=prepared();plan=reviewed(data);del plan['segments']['speech']
        with self.assertRaises(ValueError):validate(data,plan)

    def test_takes_cannot_drop_repeat_or_change_words(self):
        data=prepared();base=reviewed(data)
        for text in ['Важна.','Важна важна эффект+ивность.','Нужна эффект+ивность.']:
            plan=copy.deepcopy(base);plan['segments']['speech']['takes'][0]['units'][0]['text']=text
            with self.assertRaises(ValueError):validate(data,plan)
        plan=copy.deepcopy(base);plan['segments']['speech']['selected_take']='missing'
        with self.assertRaises(ValueError):validate(data,plan)

    def test_no_dangerous_paths_or_invalid_controls(self):
        data=prepared();base=reviewed(data)
        for rate in [True,float('nan'),float('inf'),.2,2]:
            plan=copy.deepcopy(base);plan['segments']['speech']['takes'][0]['units'][0]['rate']=rate
            with self.assertRaises(ValueError):validate(data,plan)
        for name in ['../secret.pt','/absolute.pt']:
            plan=copy.deepcopy(base);plan['voices']['E']=[name,1]
            with self.assertRaises(ValueError):validate(data,plan)

    def test_ssml_roundtrip_and_safe_phrase_splits(self):
        text='Важно <не потерять> & сохранить смысл!'
        root=ET.fromstring(compile_ssml({'text':text,'rate':.97,'pitch_pct':2},.965))
        self.assertEqual(''.join(root.itertext()),text)
        self.assertEqual(root[0].attrib,{'rate':'94%','pitch':'+2%'})
        text=('Это длинная часть, '*30)+'а это завершение.'
        self.assertEqual(' '.join(split_units(text)),text)

    def test_cache_ignores_mix_pauses_but_tracks_native_controls(self):
        data=prepared();plan=reviewed(data)
        class Fake:
            calls=0
            def generate(self,xml,voice):self.calls+=1;return b'\x10\x00'*2400
        fake=Fake()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'man10.pt').write_bytes(b'voice');cache=root/'cache';deps={'model':'fixed','adapter':'v1'}
            _,first=synthesize(data,plan,root,cache,engine=fake,dependencies=deps)
            self.assertGreater(first['synth_calls'],0)
            plan['segments']['speech']['pause_ms']=800;plan['segments']['speech']['join_ms']=200
            _,again=synthesize(data,plan,root,cache,engine=fake,dependencies=deps)
            self.assertEqual(again['synth_calls'],0)
            plan['segments']['speech']['takes'][0]['units'][0]['rate']=.94
            _,changed=synthesize(data,plan,root,cache,engine=fake,dependencies=deps)
            self.assertEqual(changed['synth_calls'],1)

    def test_take_selection_reuses_pcm_and_paragraph_pause_survives_aside(self):
        data=prepared();plan=reviewed(data);note=plan['segments']['speech'];note['pause_ms']=480
        second=copy.deepcopy(note['takes'][0]);second['id']='calmer';second['units'][0]['rate']=.94;note['takes'].append(second)
        class Fake:
            def generate(self,xml,voice):
                import numpy as np
                return (np.sin(np.arange(4800)*.05)*3000).astype('<i2').tobytes()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'man10.pt').write_bytes(b'voice');cache=root/'cache';deps={'model':'fixed'}
            rows,_=synthesize(data,plan,root,cache,True,Fake(),deps)
            note['selected_take']='calmer'
            rows,stats=synthesize(data,plan,root,cache,True,Fake(),deps)
            self.assertEqual(stats['synth_calls'],0)
            report,times,exports=assemble(rows,cache,root/'output',True)
            self.assertEqual(times[-1]['pause_ms'],480)
            self.assertEqual(times[1]['pause_ms'],95)
            self.assertEqual(len(exports),2)
            self.assertTrue((root/'output/chapter.mp3').exists())
            self.assertFalse((root/'output/chapter.pcm').exists())


class PreviewTests(unittest.TestCase):
    def test_ranges_download_and_path_boundaries(self):
        import threading,urllib.request,urllib.error
        from http.server import ThreadingHTTPServer
        from serve import handler
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);output=root/'output';output.mkdir();(output/'index.html').write_text('player');(output/'chapter.mp3').write_bytes(b'0123456789');(root/'private.txt').write_text('secret');(output/'escape.txt').symlink_to(root/'private.txt')
            server=ThreadingHTTPServer(('127.0.0.1',0),handler(output));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();base=f'http://127.0.0.1:{server.server_port}';client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                for value,expected in [('bytes=2-4',b'234'),('bytes=-3',b'789'),('bytes=7-',b'789')]:
                    with client.open(urllib.request.Request(base+'/chapter.mp3',headers={'Range':value})) as response:self.assertEqual(response.status,206);self.assertEqual(response.read(),expected)
                with client.open(base+'/chapter.mp3?download=1') as response:self.assertEqual(response.headers['Content-Disposition'],'attachment')
                for path,code in [('/chapter.mp3',416),('/escape.txt',404),('/../private.txt',404)]:
                    with self.assertRaises(urllib.error.HTTPError) as error:client.open(urllib.request.Request(base+path,headers={'Range':'bytes=30-40'}))
                    self.assertEqual(error.exception.code,code)
            finally:server.shutdown();server.server_close();thread.join()

if __name__=='__main__':unittest.main()
