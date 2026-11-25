# Source and dependency notices

Dataset provenance supplied with the training export:

Egg Candling v3, workspace egg-incubator-jxh2r, project egg-candling-eopkt, via Roboflow. Source declared CC BY 4.0. https://universe.roboflow.com/egg-incubator-jxh2r/egg-candling-eopkt/dataset/3

Changes: polygons converted to boxes, detection labels consolidated into egg, grayscale square single-egg crops, inferred-group split, detector and classifier training. See models/SOURCE_DATASET.txt and models/dataset_audit.json. Source physiological labels remain unverified.

Ultralytics source/license: https://github.com/ultralytics/ultralytics/tree/v8.3.221 and https://www.ultralytics.com/license . Ultralytics distributes its open-source software under AGPL-3.0 and offers commercial licensing. Preserve applicable notices and source availability obligations when distributing/hosting this derivative demo, or use the appropriate commercial arrangement. This archive includes the application source; it does not override upstream software or model terms. The supplied training notebook is included under training/ as model-building context.

Other dependencies retain their upstream licenses: PyTorch, torchvision, FastAPI, Starlette, Uvicorn, NumPy, Pillow, python-multipart, OpenCV and their dependencies. Installed license files remain in the container's site-packages and system package metadata. No license grant to third-party assets beyond their existing terms is implied.
