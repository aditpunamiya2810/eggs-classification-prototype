"""Behavior tests use injected predictions; they do not measure model accuracy."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from PIL import Image
from eggscope.engine import ModelService, valid_box, egg_crop, capture_issues


class Tensor:
    def __init__(self,rows):self.rows=np.array(rows,dtype=float)
    def cpu(self):return self
    def numpy(self):return self.rows
    def tolist(self):return self.rows.tolist()


class Detector:
    names={0:'egg'}
    def __init__(self,rows):self.rows=rows;self.source=None
    def predict(self,**kw):
        self.source=kw['source']
        return [SimpleNamespace(boxes=SimpleNamespace(data=Tensor(self.rows)))]


class Classifier:
    names={0:'Fertile',1:'Infertile'}
    def __init__(self,scores=(.92,.08)):self.calls=0;self.scores=scores
    def predict(self,**kw):
        self.calls+=1
        return [SimpleNamespace(probs=SimpleNamespace(data=Tensor(self.scores)))]


def service(rows=None):
    svc=ModelService();svc.model=Detector(rows if rows is not None else [[160,120,480,520,.9,0]])
    svc.classifier=Classifier();svc.config={}
    svc.info=dict(profile=dict(confidence=.25,imgsz=960,nms_iou=.6,max_det=500),device='cpu',
        classes=[dict(id=i,name=n) for i,n in enumerate(['egg','Fertile','Infertile','Unable to assess'])],
        evaluation_status='PROVISIONAL',pipeline=True,preprocessing='grayscale_rgb',classifier_modes=['single'])
    return svc


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        rng=np.random.default_rng(42)
        pixels=rng.integers(30,220,(640,640),dtype=np.uint8)
        self.image=Image.fromarray(pixels).convert('RGB')

    def test_invalid_boxes_never_count(self):
        rows=[[1,640,300,640,.99,0],[1,2,float('nan'),40,.9,0],
              [30,30,20,40,.9,0],[-100,-100,-5,-5,.9,0],[160,120,480,520,.9,0]]
        result=service(rows).predict(self.image)
        self.assertEqual(result['total'],1)
        self.assertEqual(result['invalid_boxes_discarded'],4)
        self.assertEqual(sum(result['counts'].values()),1)

    def test_unconfirmed_candling_cannot_classify(self):
        svc=service();result=svc.predict(self.image,setup_confirmed=False)
        self.assertEqual(svc.classifier.calls,0)
        self.assertEqual(result['detections'][0]['fertility_status'],'unassessed')
        self.assertEqual(result['counts']['Unable to assess'],1)

    def test_tray_never_uses_single_only_classifier(self):
        svc=service();result=svc.predict(self.image,setup_confirmed=True,capture_mode='tray')
        self.assertEqual(svc.classifier.calls,0)
        self.assertEqual(result['fertility_assessed'],0)
        self.assertTrue(any('Tray fertility' in s for s in result['detections'][0]['assessment_issues']))

    def test_explicit_experimental_tray_classifies_each_eligible_crop(self):
        svc=service([[80,100,260,400,.9,0],[350,100,530,400,.85,0]])
        result=svc.predict(self.image,setup_confirmed=True,capture_mode='tray',experimental_tray=True)
        self.assertEqual(svc.classifier.calls,2)
        self.assertEqual(result['fertility_assessed'],2)
        self.assertTrue(result['experimental_tray_classification'])
        self.assertEqual([d['egg_index'] for d in result['detections']],[1,2])
        self.assertTrue(all(d['experimental'] and d['assessment_warnings'] for d in result['detections']))

    def test_experimental_tray_still_requires_candling_confirmation(self):
        svc=service()
        result=svc.predict(self.image,capture_mode='tray',experimental_tray=True)
        self.assertEqual(svc.classifier.calls,0)
        self.assertEqual(result['fertility_assessed'],0)

    def test_supported_capture_keeps_detection_and_fertility_scores_separate(self):
        svc=service();result=svc.predict(self.image,setup_confirmed=True)
        det=result['detections'][0]
        self.assertEqual(det['label'],'Fertile');self.assertEqual(det['class_id'],1)
        self.assertEqual(det['confidence'],.9);self.assertEqual(det['fertility_confidence'],.92)
        self.assertEqual(result['fertility_assessed'],1)

    def test_ambiguous_classifier_abstains(self):
        svc=service();svc.classifier=Classifier((.55,.45))
        result=svc.predict(self.image,setup_confirmed=True)
        self.assertEqual(result['detections'][0]['label'],'Unable to assess')

    def test_low_quality_capture_does_not_classify(self):
        svc=service();result=svc.predict(Image.new('RGB',(640,640),'white'),setup_confirmed=True)
        self.assertEqual(svc.classifier.calls,0)
        self.assertEqual(result['fertility_assessed'],0)

    def test_multiple_eggs_reject_single_mode_assessment(self):
        svc=service([[160,120,480,520,.9,0],[30,40,140,180,.8,0]])
        result=svc.predict(self.image,setup_confirmed=True)
        self.assertEqual(svc.classifier.calls,0);self.assertEqual(result['total'],2)


if __name__=='__main__':unittest.main()
