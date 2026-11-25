from pathlib import Path
import hashlib
import json


def load_bundled_model(service,model_dir,settings):
    root=Path(model_dir).resolve()
    digests=json.loads((root/'sha256.json').read_text())
    for name in ['best.pt','fertility.pt','inference_config.json']:
        path=root/name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digests.get(name):
            raise RuntimeError(f'Bundled model integrity check failed: {name}')
    config=json.loads((root/'inference_config.json').read_text())
    if config.get('pipeline')!='egg_detection_then_fertility':raise RuntimeError('Expected the two-stage deployment profile.')
    import torch
    torch.set_num_threads(settings.cpu_threads)
    service.load(dict(name='EggScope bundled models',source='bundled deployment',format='pt',
        path=str(root/'best.pt'),classifier_path=str(root/'fertility.pt'),
        metadata={'inference_config.json':config}),device=settings.device)
