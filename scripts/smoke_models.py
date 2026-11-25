"""Run during container build, with actual bundled weights on CPU."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image
from eggscope.bundle import load_bundled_model
from eggscope.config import Settings
from eggscope.engine import ModelService
service=ModelService()
load_bundled_model(service,Path(__file__).resolve().parents[1]/'models',Settings())
assert service.status()['loaded']
service.predict(Image.new('RGB',(960,960),128),return_image=True,capture_mode='tray')
result=service.classifier.predict(Image.new('RGB',(224,224),128),imgsz=224,device='cpu',verbose=False)[0]
probs=result.probs.data.cpu().numpy()
assert len(probs)==2 and np.isfinite(probs).all()
assert set(str(v).lower() for v in service.classifier.names.values())=={'fertile','infertile'}
print('Bundled detector and classifier inference smoke checks passed.')
