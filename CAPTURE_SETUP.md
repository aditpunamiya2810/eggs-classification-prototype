# Capture setup: two separately validated modes

No physical setup has yet been validated with the new models. This is an engineering capture protocol to test, not a claim of flawless operation. A model score or passing the basic image checks does not establish fertility or that the hardware matches training.

## Single-egg station

Use a commercial LED egg candler in a dark enclosure, a stable egg holder, a matte dark surround and a rigid camera mount. Position the light behind/below the egg through a small opening so light travels through the egg; shield exposed light around the shell. Avoid a hot lamp and minimize time outside incubation conditions. Do not stare directly at the light source.

Point the camera at the same side of the egg from a repeatable angle. Keep the full egg visible with a border. Set camera distance by the image, rather than prescribing a universal distance: lens field of view differs. A useful initial target is one egg occupying 20–50% of frame area, with its short side at least 150 source pixels. These are starting design targets, not measured optimum settings. The app's provisional rejection floor is 96 pixels.

Use at least a 1080p camera when available; mount it first, focus on the egg, then lock focus, exposure, gain and white balance in the camera controls. Adjust exposure until the shell has visible detail rather than a featureless white patch or solid black region. Keep the camera, lens, mounting distance, enclosure, light and egg orientation unchanged between data collection and testing. Record actual values in the capture manifest. The browser may not expose every camera setting; use the camera's own software when necessary.

Use the same egg species, shell-colour range and incubation-day window represented by verified labels. These ranges are not documented in the supplied dataset, so the supplied classifier cannot establish a validated day window. Candling appearance changes through incubation. Extension guidance describes early testing around 4–7 days and notes that an apparently clear egg can include early embryonic loss; visible appearance is not an infallible measure of fertilization [1]. Do not silently label an egg Infertile because it is dark, clear, uncandled or difficult to image.

In EggScope choose Single-egg station. Confirm the candling setup only after documenting the actual hardware and compatible biological stage. If any capture check fails or the scores are ambiguous, the app returns Unable to assess. The checkbox records an operator statement; it does not verify the setup automatically.

## Tray lightbox

Use a uniform LED lightbox, stable tray registration and a rigid camera mount approximately perpendicular to the tray plane. Mask light leaking between eggs and avoid direct bright strips in view. Each egg needs transmitted light, a complete visible outline and enough spacing that neighbours do not obscure its contour. Keep the whole intended tray region in frame. Exclude unrelated machine areas with a fixed ROI, and use the same ROI for training and deployment.

Set resolution and field of view from the smallest/farthest egg. Aim initially for at least 100–150 pixels across each egg's short side in the analyzed source crop; increase resolution or use multiple camera views if one view cannot provide that across the tray. A larger imgsz cannot recover detail that the camera did not capture. These figures are engineering starting points, not validated operating limits.

Check light uniformity at the centre and corners using the same reference egg at each location. Match focus/exposure across the tray. Collect variation in egg positions, shell colours and expected tray occupancies, including partial/empty trays and machine-only background. Capture some failed conditions too and label them as unsuitable images, not Infertile.

In EggScope choose Tray lightbox. The supplied recovery classifier deliberately leaves tray fertility unassessed: the source has zero Fertile tray annotations. Detection output is experimental. To enable tray fertility later, collect verified Fertile and Infertile egg examples on multiple independent trays/sessions, retrain, evaluate detector-crop classification end to end and publish a separately validated tray profile. The optional experimental tray checkbox permits a demo of eligible crop predictions only; it does not make the tray profile validated. Do not edit classifier_modes to claim validation.

## What the app checks

For the two-stage bundle, detection runs even when fertility cannot be assessed. Invalid/nonfinite/zero-area boxes are excluded before counting. Fertility requires operator confirmation, a supported mode, adequate crop size, full-frame visibility, usable contrast/exposure, and a provisional focus check. Single mode additionally requires exactly one detected egg and a reasonable image-area fraction.

The checks use draft thresholds: minimum 96 px short side; area 12–85% for single mode; >25% pixels at grayscale 251–255 or >80% at 0–4 rejected; grayscale standard deviation below 6 rejected; Laplacian variance below 10 after resizing the crop to 224 square rejected. These checks can miss bad captures and reject some useful captures. They need calibration on your camera; they are not an out-of-distribution detector.

The classifier abstains below score 0.80 or a top-two score gap of 0.20. These thresholds are provisional, not calibrated probabilities or guaranteed error rates. Uncandeled eggs never become Infertile training examples.

## Validate every setup before claiming support

1. Assign setup_id, camera settings, egg/tray IDs, session IDs, incubation day and verification method. Reserve entire independent eggs/trays/sessions for validation; adjacent frames of the same tray do not become independent examples by changing split.
2. Use development captures to select focus, distance, exposure, light placement, input size and rejection thresholds. Freeze a setup profile before collecting a final independent test.
3. Have fertility/development labels verified by an appropriate poultry expert or documented outcome. Keep fertilization, live development and early loss distinct in records; the legacy two-label dataset may conflate them.
4. Measure detection precision/recall, missed/duplicate eggs, false background boxes, per-class fertility errors and the fraction returned Unable to assess. Report end-to-end results from detector crops, not only classification of perfect ground-truth crops.
5. Repeat with a different day/session, different eggs and the intended tray positions, shell colours and incubation window. Set acceptance targets for your project before reviewing the final test; choose sample size from the required confidence in the error rate, not an arbitrary image count.
6. Changing camera, light, enclosure, lens, exposure profile or supported incubation stage creates a new setup to validate. Repositioning a camera without evaluation is not a supported setup change.

The bundled exploratory split keeps the entire known tray series in TRAIN and uses only single eggs for validation/test. It cannot provide a tray accuracy figure. Numeric filename grouping is conservative but not verified physical egg identity. All old source splits have already been inspected and are development data; collect a new final holdout.

## Initial setup record

Copy setup_profile_template.json for each physical setup. Record a reference image plus a representative short video and fill capture_manifest_template.csv as you collect labelled examples. Reference images are for operator comparison; this version does not automatically certify a setup match.

References:

[1] Mississippi State University Extension, Testing incubated eggs for embryo development: https://www.accessibility.extension.msstate.edu/agriculture/livestock/poultry/testing-incubated-eggs-for-embryo-development

[2] Utah State University Extension, Hatching and Caring for Chicks: https://extension.usu.edu/utah4h/research/hatching-and-caring-for-chicks

[3] Ultralytics prediction settings and supported sources: https://docs.ultralytics.com/modes/predict/

## Experimental tray classification in the timestamped prototype

The app now offers an explicit Try fertility predictions for each tray egg option. It uses the existing single-egg classifier on qualifying tray crops without claiming validated tray support. It is off by default; candling confirmation, adequate crop resolution, complete outlines, quality checks and classifier score/margin gates still apply. Predictions and CSV rows carry an experimental flag. This option does not change classifier_modes in the trained model profile and is not evidence of tray generalization. Collect and evaluate verified Fertile/Infertile tray data before treating these outputs as supported.

Top-down imaging is an engineering starting point for trays, not a guarantee or a universal requirement. Support depends on representative data from the actual viewing angle, lighting and biological stage.
