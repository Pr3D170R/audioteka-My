"""Isolated native Silero synthesis adapter; mixing code is not part of its cache identity."""
import contextlib,io,re,xml.etree.ElementTree as ET
from pathlib import Path

SAMPLE_RATE=24000

class NativeSynth:
    def __init__(self,root):
        self.root=Path(root);self.model=None

    def generate(self,xml,voice):
        # A printed ellipsis denotes silence, not a word for the model to invent.
        if not re.search('[А-Яа-яЁё]', ''.join(ET.fromstring(xml).itertext())):
            return bytes(48*250)
        import numpy as np
        import torch
        if self.model is None:
            torch.set_num_threads(1);torch.backends.mkldnn.enabled=False;torch.set_grad_enabled(False)
            # Match the legacy driver: avoid costly profiling of the packaged JIT model.
            torch._C._set_graph_executor_optimize(False)
            self.model=torch.package.PackageImporter(str(self.root/'ru.pt')).load_pickle('tts_models','model')
        torch.manual_seed(0)
        opts={'speaker':'random','voice_path':str(self.root/voice)} if voice.endswith('.pt') else {'speaker':voice}
        with contextlib.redirect_stdout(io.StringIO()):
            audio=self.model.apply_tts(ssml_text=xml,sample_rate=SAMPLE_RATE,put_accent=True,put_yo=False,**opts).numpy().copy()
        active=np.flatnonzero(abs(audio)>.0025)
        if len(active)<100:raise ValueError('Model generated empty speech')
        audio=audio[max(0,active[0]-900):min(len(audio),active[-1]+1600)]
        fade=min(120,len(audio)//8);audio[:fade]*=np.linspace(0,1,fade);audio[-fade:]*=np.linspace(1,0,fade)
        return (np.clip(audio,-1,1)*32767).astype('<i2').tobytes()
