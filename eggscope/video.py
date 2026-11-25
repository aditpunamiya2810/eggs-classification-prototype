"""Sequential video decoding: one prediction per decoded frame, without seeking."""
from datetime import datetime, timezone
import math
from PIL import Image


def video_packets(path,service,confidence,capture_mode,setup_confirmed,experimental_tray=False,settings=None,cancel=None):
    import time
    started=time.monotonic()
    import cv2
    capture=cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():raise ValueError('Video codec could not be opened. Try H.264 MP4.')
        fps=float(capture.get(cv2.CAP_PROP_FPS))
        fps=fps if math.isfinite(fps) and fps>0 else None
        total=float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        total=int(total) if math.isfinite(total) and total>0 else None
        if settings and total and total>settings.max_video_frames:raise ValueError('Video exceeds frame limit. Trim the clip first.')
        if settings and total and fps and total/fps>settings.max_video_seconds+.1:raise ValueError('Video exceeds duration limit. Trim the clip first.')
        yield {'type':'start','reported_total_frames':total,'reported_fps':fps}
        index=0;previous_time=-1
        while True:
            if cancel and cancel.is_set():return
            if settings and time.monotonic()-started>settings.max_job_seconds:raise ValueError('Processing time limit reached; CSV contains completed frames only.')
            ok,frame=capture.read()
            if not ok:break
            height,width=frame.shape[:2]
            if settings and width*height>settings.max_video_pixels:raise ValueError('Use a video at 1920 × 1080 pixels or smaller.')
            if settings and index>=settings.max_video_frames:raise ValueError('Frame limit reached; CSV contains completed frames only.')
            position=float(capture.get(cv2.CAP_PROP_POS_MSEC))/1000
            if math.isfinite(position) and position>=0 and (index==0 or position>previous_time):
                video_time=position;basis='decoder_timestamp'
            elif fps:
                video_time=index/fps;basis='frame_index_over_reported_fps'
            else:
                video_time=None;basis='unavailable'
            if video_time is not None:previous_time=video_time
            if settings and video_time is not None and video_time>settings.max_video_seconds:raise ValueError('Duration limit reached; CSV contains completed frames only.')
            rgb=Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
            result=service.predict(rgb,confidence=confidence,capture_mode=capture_mode,
                setup_confirmed=setup_confirmed,experimental_tray=experimental_tray,return_image=True)
            index+=1
            result.update(source_frame_number=index,video_time_seconds=video_time,
                          video_timestamp_basis=basis,processed_at_utc=datetime.now(timezone.utc).isoformat())
            yield {'type':'frame','frame':result}
        if index==0:raise ValueError('No video frames could be decoded.')
        yield {'type':'complete','frames_processed':index,'reported_total_frames':total,
               'reported_count_matches':None if total is None else index==total,
               'note':'All frames returned by the decoder were analyzed. A reported-count mismatch may indicate a truncated/unsupported file. Timing falls back to frame index / FPS if decoder timestamps are unavailable.'}
    finally:
        capture.release()
