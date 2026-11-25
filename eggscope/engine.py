"""Lazy-loaded YOLO inference. No pretrained fallback or simulated detections."""
from __future__ import annotations

import base64
import colorsys
import io
import math
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageStat
import numpy as np


def finite_setting(value, default, low, high, integer=False):
    try:
        number = float(value)
        if not low <= number <= high:
            return default
        return int(number) if integer else number
    except (TypeError, ValueError, OverflowError):
        return default


def profile_from_metadata(metadata):
    cfg = metadata.get('inference_config.json', {})
    operating = metadata.get('validation_operating_metrics.json', {})
    experiment = metadata.get('experiment_config.json', {})
    train = experiment.get('train_args', {})
    size = finite_setting(
        cfg.get('imgsz', train.get('imgsz')), 960, 320, 1920, True
    )
    size = max(320, min(1920, round(size / 32) * 32))

    return {
        'confidence': finite_setting(
            cfg.get('confidence', operating.get('threshold')),
            .25, .01, .99
        ),
        'imgsz': size,
        'nms_iou': finite_setting(cfg.get('nms_iou'), .60, .10, .95),
        'max_det': finite_setting(
            cfg.get('max_det'), 300, 1, 2000, True
        ),
    }


def color_for(name, index):
    key = name.casefold()

    if key == 'fertile':
        return '#37bfa0'
    if key == 'infertile':
        return '#ef9a68'
    if key in {'uncandeled', 'uncandled', 'uncandled egg'}:
        return '#9a9ce8'

    r, g, b = colorsys.hsv_to_rgb((index * .618) % 1, .55, .88)
    return '#%02x%02x%02x' % (
        int(r * 255), int(g * 255), int(b * 255)
    )


def annotated_jpeg(image, detections):
    canvas = image.copy().convert('RGB')
    draw = ImageDraw.Draw(canvas)
    line = max(2, round(min(canvas.size) / 300))
    font = ImageFont.load_default()

    for item in detections:
        x1, y1, x2, y2 = item['box']
        color = item['color']

        draw.rectangle(
            (x1, y1, x2, y2),
            outline=color,
            width=line
        )

        text = (
            f"Egg {item.get('egg_index', '?')}: "
            f"{item['label']} box {item['confidence']:.0%}"
        )

        if item.get('experimental'):
            text += ' EXPERIMENTAL'

        if item.get('fertility_confidence') is not None:
            text += f" fertility {item['fertility_confidence']:.0%}"

        text = text.encode('ascii', errors='replace').decode()
        bounds = draw.textbbox((0, 0), text, font=font)

        tw = bounds[2] - bounds[0] + 10
        th = bounds[3] - bounds[1] + 8
        x = min(x1, max(0, canvas.width - tw))
        y = max(0, y1 - th)

        draw.rectangle((x, y, x + tw, y + th), fill=color)
        draw.text(
            (x + 5, y + 3 - bounds[1]),
            text,
            font=font,
            fill='#10241f'
        )

    output = io.BytesIO()
    canvas.save(output, format='JPEG', quality=88)
    return base64.b64encode(output.getvalue()).decode('ascii')


def valid_box(row, width, height):
    """Reject invalid geometry before counts/drawing."""
    if len(row) < 6 or not all(
        math.isfinite(float(v)) for v in row[:6]
    ):
        return None

    x1, y1, x2, y2, score, cid = map(float, row[:6])

    if not cid.is_integer() or not 0 <= score <= 1:
        return None

    box = [
        max(0, min(width, x1)),
        max(0, min(height, y1)),
        max(0, min(width, x2)),
        max(0, min(height, y2)),
    ]

    if box[2] - box[0] <= 1 or box[3] - box[1] <= 1:
        return None

    return box, score, int(cid)


def egg_crop(image, box):
    x1, y1, x2, y2 = box
    dx = (x2 - x1) * .05
    dy = (y2 - y1) * .05

    region = (
        max(0, math.floor(x1 - dx)),
        max(0, math.floor(y1 - dy)),
        min(image.width, math.ceil(x2 + dx)),
        min(image.height, math.ceil(y2 + dy)),
    )

    crop = image.crop(region).convert('L').convert('RGB')
    side = max(crop.size)
    canvas = Image.new('RGB', (side, side), (114, 114, 114))

    canvas.paste(
        crop,
        ((side - crop.width) // 2, (side - crop.height) // 2)
    )
    return canvas


def capture_issues(image, box, mode, count, confirmed):
    issues = []

    if not confirmed:
        issues.append(
            'Confirm the candling setup and incubation-stage '
            'compatibility first.'
        )

    if mode == 'single' and count != 1:
        issues.append(
            'Single-egg mode requires exactly one detected egg.'
        )

    x1, y1, x2, y2 = box

    if min(x2 - x1, y2 - y1) < 96:
        issues.append(
            'Egg crop is too small for this provisional profile '
            '(96 px minimum side).'
        )

    if (
        x1 <= 1 or y1 <= 1
        or x2 >= image.width - 1
        or y2 >= image.height - 1
    ):
        issues.append(
            'Egg touches an image edge; capture the complete egg.'
        )

    if mode == 'single' and not (
        .12
        <= (x2 - x1) * (y2 - y1) / (image.width * image.height)
        <= .85
    ):
        issues.append(
            'Adjust framing: the single egg should occupy '
            'approximately 12–85% of the image area.'
        )

    gray = image.crop(
        (
            math.floor(x1),
            math.floor(y1),
            math.ceil(x2),
            math.ceil(y2),
        )
    ).convert('L')

    hist = gray.histogram()
    n = sum(hist)

    if sum(hist[251:]) / max(n, 1) > .25:
        issues.append('Egg crop has excessive bright clipping.')

    if sum(hist[:5]) / max(n, 1) > .80:
        issues.append('Egg crop has excessive dark clipping.')

    if ImageStat.Stat(gray).stddev[0] < 6:
        issues.append('Egg crop has very little visible contrast.')

    focus = np.asarray(gray.resize((224, 224)), dtype=float)
    lap = (
        focus[:-2, 1:-1]
        + focus[2:, 1:-1]
        + focus[1:-1, :-2]
        + focus[1:-1, 2:]
        - 4 * focus[1:-1, 1:-1]
    )

    if float(lap.var()) < 10:
        issues.append(
            'Egg crop may be out of focus; refocus and recapture.'
        )

    return issues


class ModelService:
    def __init__(self):
        self.lock = threading.RLock()
        self.model = None
        self.classifier = None
        self.info = None
        self.torch = None
        self.config = {}

    def status(self):
        with self.lock:
            return {
                'loaded': self.model is not None,
                'model': self.info,
            }

    def load(self, candidate, device='auto'):
        if device not in {'auto', 'cpu', 'cuda'}:
            raise ValueError('Device must be auto, cpu or cuda.')

        try:
            import torch
            from ultralytics import YOLO
        except ImportError as exc:
            raise ValueError(
                'Install requirements.txt and restart the server.'
            ) from exc

        cuda = torch.cuda.is_available()

        if device == 'cuda' and not cuda:
            raise ValueError(
                'CUDA is unavailable; choose CPU or Auto.'
            )

        selected = 0 if cuda and device != 'cpu' else 'cpu'

        if candidate['format'] == 'onnx':
            if device == 'cuda':
                raise ValueError('Select CPU/Auto for ONNX.')
            selected = 'cpu'

        with self.lock:
            meta = candidate.get('metadata', {})
            cfg = meta.get('inference_config.json', {})
            profile = profile_from_metadata(meta)

            loaded = YOLO(str(candidate['path']), task='detect')

            if loaded.task != 'detect':
                raise ValueError(
                    'Choose the detection best.pt from your '
                    'deployment bundle.'
                )

            if candidate['format'] == 'pt':
                loaded.to(selected)

            raw_names = loaded.names
            names = [
                str(raw_names[i]) for i in range(len(raw_names))
            ]

            pipeline = (
                cfg.get('pipeline') == 'egg_detection_then_fertility'
            )

            if pipeline and [n.casefold() for n in names] != ['egg']:
                raise ValueError(
                    'The two-stage profile requires a '
                    'single-class egg detector.'
                )

            if cfg.get('preprocessing', 'rgb') not in {
                'rgb', 'grayscale_rgb'
            }:
                raise ValueError('Unsupported preprocessing profile.')

            classifier = None

            if pipeline and candidate.get('classifier_path'):
                classifier = YOLO(
                    str(candidate['classifier_path']),
                    task='classify'
                )

                if (
                    classifier.task != 'classify'
                    or set(classifier.names.values())
                    != {'Fertile', 'Infertile'}
                ):
                    raise ValueError(
                        'fertility.pt must classify Fertile '
                        'and Infertile only.'
                    )

                classifier.to(selected)

            notices = []

            if not pipeline:
                notices.append(
                    'Legacy joint model: Uncandeled means not '
                    'candled; its fertility is unknown. Labels '
                    'are raw source-model predictions.'
                )

            if pipeline and classifier is None:
                notices.append(
                    'Detector loaded without fertility.pt: '
                    'fertility remains unassessed.'
                )

            notices.append(
                'Capture checks are provisional rejection checks, '
                'not proof of setup compatibility or accuracy.'
            )

            # Initialize both predictors using a writable directory.
            started = time.perf_counter()

            loaded.predict(
                source=Image.new(
                    'RGB',
                    (profile['imgsz'], profile['imgsz'])
                ),
                imgsz=profile['imgsz'],
                conf=.99,
                iou=profile['nms_iou'],
                max_det=profile['max_det'],
                device=selected,
                rect=False,
                half=False,
                verbose=False,
                project="/tmp/eggscope-runs",
                name="predict",
                exist_ok=True,
                save=False
            )

            if classifier is not None:
                classifier.predict(
                    source=Image.new('RGB', (224, 224)),
                    imgsz=224,
                    device=selected,
                    verbose=False,
                    project="/tmp/eggscope-runs",
                    name="predict",
                    exist_ok=True,
                    save=False
                )

            if selected == 0:
                torch.cuda.synchronize()

            classes = (
                names if not pipeline
                else ['egg', 'Fertile', 'Infertile', 'Unable to assess']
            )

            # Replace active models only after successful warmup.
            self.model = loaded
            self.classifier = classifier
            self.config = cfg
            self.torch = torch

            self.info = dict(
                name=candidate['name'],
                source=candidate['source'],
                format=candidate['format'],
                device='cuda' if selected == 0 else 'cpu',
                hardware=(
                    torch.cuda.get_device_name(0)
                    if selected == 0 else 'Local CPU'
                ),
                cuda_available=cuda,
                torch_version=torch.__version__,
                cpu_threads=torch.get_num_threads(),
                warmup_ms=round(
                    (time.perf_counter() - started) * 1000, 2
                ),
                classes=[
                    {'id': i, 'name': n, 'color': color_for(n, i)}
                    for i, n in enumerate(classes)
                ],
                profile=profile,
                evaluation_status=cfg.get(
                    'evaluation_status', 'PROVISIONAL'
                ),
                class_semantics_verified=False,
                source_grouping_status=cfg.get(
                    'source_grouping_status', 'unknown / inferred'
                ),
                metadata_files=list(meta),
                notices=notices,
                held_out_metrics=meta.get(
                    'held_out_test_metrics.json'
                ),
                kaggle_latency=meta.get('latency_kaggle.json'),
                pipeline=pipeline,
                classifier_loaded=classifier is not None,
                classifier_modes=cfg.get(
                    'classifier_modes', ['single']
                ),
                preprocessing=cfg.get('preprocessing', 'rgb'),
            )

            return self.status()

    def predict(
        self,
        image,
        confidence=None,
        imgsz=None,
        nms_iou=None,
        return_image=False,
        capture_mode='single',
        setup_confirmed=False,
        experimental_tray=False,
    ):
        with self.lock:
            if self.model is None or self.info is None:
                raise ValueError('Load your trained model first.')

            if capture_mode not in {'single', 'tray'}:
                raise ValueError(
                    'Choose single or tray capture mode.'
                )

            cfg = self.info['profile']
            conf = (
                cfg['confidence']
                if confidence is None else confidence
            )
            size = cfg['imgsz'] if imgsz is None else imgsz
            iou = cfg['nms_iou'] if nms_iou is None else nms_iou

            if (
                not .01 <= conf <= .99
                or not .1 <= iou <= .95
                or not 320 <= size <= 1920
                or size % 32
            ):
                raise ValueError(
                    'Invalid confidence, image size, '
                    'or overlap setting.'
                )

            if (
                self.info.get('format') == 'onnx'
                and size != cfg['imgsz']
            ):
                raise ValueError('Use the saved ONNX input size.')

            device = 0 if self.info['device'] == 'cuda' else 'cpu'

            model_image = (
                image.convert('L').convert('RGB')
                if self.info.get('preprocessing') == 'grayscale_rgb'
                else image
            )

            if device == 0:
                self.torch.cuda.synchronize()

            started = time.perf_counter()

            result = self.model.predict(
                source=model_image,
                imgsz=size,
                conf=conf,
                iou=iou,
                max_det=cfg['max_det'],
                device=device,
                half=False,
                rect=False,
                verbose=False,
                project="/tmp/eggscope-runs",
                name="predict",
                exist_ok=True,
                save=False
            )[0]

            values = result.boxes.data.cpu().numpy().tolist()
            detections = []
            invalid = 0

            names = getattr(
                self.model,
                'names',
                {
                    i: c['name']
                    for i, c in enumerate(self.info['classes'])
                }
            )

            for row in values:
                parsed = valid_box(row, image.width, image.height)

                if parsed is None:
                    invalid += 1
                    continue

                box, score, cid = parsed

                if cid not in names:
                    invalid += 1
                    continue

                label = str(names[cid])
                w = box[2] - box[0]
                h = box[3] - box[1]

                detections.append(
                    dict(
                        class_id=cid,
                        label=label,
                        confidence=round(score, 5),
                        box=[round(v, 2) for v in box],
                        color=color_for(label, cid),
                        elongated_box=max(w / h, h / w) > 6,
                        object_label='egg',
                        fertility_status='unassessed',
                        candling_status='not_confirmed',
                    )
                )

            pipeline = self.info.get('pipeline', False)

            experimental = bool(
                pipeline
                and capture_mode == 'tray'
                and experimental_tray
                and capture_mode not in self.info.get(
                    'classifier_modes', ['single']
                )
            )

            for index, item in enumerate(detections, 1):
                item['egg_index'] = index
                item['experimental'] = experimental

            if pipeline:
                for item in detections:
                    issues = capture_issues(
                        image,
                        item['box'],
                        capture_mode,
                        len(detections),
                        setup_confirmed
                    )

                    item['candling_status'] = (
                        'operator_confirmed'
                        if setup_confirmed else 'not_confirmed'
                    )

                    if (
                        capture_mode not in self.info.get(
                            'classifier_modes', ['single']
                        )
                        and not experimental
                    ):
                        issues.append(
                            'Tray fertility is unsupported by '
                            'this model profile; use the '
                            'single-egg station.'
                        )

                    if self.classifier is None:
                        issues.append(
                            'Fertility classifier is not loaded.'
                        )

                    if item['elongated_box']:
                        issues.append(
                            'Elongated detection needs '
                            'localization review.'
                        )

                    item['assessment_issues'] = issues
                    item['assessment_warnings'] = (
                        [
                            'Experimental tray crop prediction: '
                            'this classifier was trained and '
                            'evaluated on single eggs only.'
                        ]
                        if experimental else []
                    )

                    if not issues:
                        probs = self.classifier.predict(
                            source=egg_crop(
                                model_image, item['box']
                            ),
                            imgsz=224,
                            device=device,
                            verbose=False,
                            project="/tmp/eggscope-runs",
                            name="predict",
                            exist_ok=True,
                            save=False
                        )[0].probs

                        probabilities = probs.data.cpu().tolist()
                        ranking = sorted(
                            range(len(probabilities)),
                            key=lambda i: probabilities[i],
                            reverse=True
                        )

                        top, second = ranking[:2]
                        score = float(probabilities[top])
                        gap = score - float(probabilities[second])

                        item['fertility_confidence'] = round(
                            score, 5
                        )

                        threshold = finite_setting(
                            self.config.get('classifier_confidence'),
                            .8, .5, .99
                        )
                        margin = finite_setting(
                            self.config.get('classifier_margin'),
                            .2, 0, 1
                        )

                        if score >= threshold and gap >= margin:
                            item['label'] = str(
                                self.classifier.names[top]
                            )
                            item['fertility_status'] = 'predicted'
                        else:
                            item['assessment_issues'].append(
                                'Ambiguous fertility scores; '
                                'review the egg manually.'
                            )

                    if item['fertility_status'] != 'predicted':
                        item['label'] = 'Unable to assess'

                    item['color'] = color_for(
                        item['label'], item['class_id']
                    )
                    item['detection_class_id'] = item['class_id']
                    item['class_id'] = next(
                        c['id']
                        for c in self.info['classes']
                        if c['name'] == item['label']
                    )
            else:
                for item in detections:
                    item['assessment_issues'] = [
                        'Legacy dataset-label prediction; '
                        'fertility is not independently assessed.'
                    ]

                    if item['label'].casefold() in {
                        'uncandeled', 'uncandled'
                    }:
                        item['candling_status'] = (
                            'predicted_not_candled'
                        )

            if device == 0:
                self.torch.cuda.synchronize()

            elapsed = (time.perf_counter() - started) * 1000

            counts = {
                c['name']: 0 for c in self.info['classes']
            }

            for detection in detections:
                label = detection['label']
                counts[label] = counts.get(label, 0) + 1

            render = time.perf_counter()

            packet = dict(
                detections=detections,
                counts=counts,
                total=len(detections),
                inference_ms=round(elapsed, 2),
                width=image.width,
                height=image.height,
                settings=dict(
                    confidence=conf,
                    imgsz=size,
                    nms_iou=iou
                ),
                evaluation_status=self.info['evaluation_status'],
                invalid_boxes_discarded=invalid,
                elongated_boxes=sum(
                    d['elongated_box'] for d in detections
                ),
                capture_mode=capture_mode,
                setup_confirmed=setup_confirmed,
                assessment_scope=(
                    'Experimental source-label predictions, '
                    'not verified fertility.'
                ),
                experimental_tray_classification=experimental,
                fertility_assessed=sum(
                    d['fertility_status'] == 'predicted'
                    for d in detections
                ),
            )

            if return_image:
                packet['annotated_jpeg'] = annotated_jpeg(
                    image, detections
                )

            packet['annotation_ms'] = (
                round((time.perf_counter() - render) * 1000, 2)
                if return_image else 0
            )

            return packet
