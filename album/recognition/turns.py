"""On-demand orientation hints. Use only the bundled, pinned local face detector."""
import hashlib
import json
import math
from pathlib import Path
import sys


def upright(row):
    """Only nearly level eyes above the nose and mouth support a turn."""
    if len(row) != 15 or not all(map(math.isfinite, row)):
        return 0.
    _, _, w, h, x1, y1, x2, y2, _, nose, _, left, _, right, confidence = row
    if (min(w, h) < 30 or abs(x1-x2) < 10 or abs(y1-y2) > .40 * abs(x1-x2)
            or not max(y1,y2) < nose < min(left,right) or min(left,right)-max(y1,y2) < h*.18):
        return 0.
    return float(confidence)


def suggest(scores):
    """A strong upright detection vetoes turning a group or a tilted head."""
    winner = max(range(4), key=scores.__getitem__)
    if not winner or scores[winner] < .88 or scores[0] >= .78:
        return 0
    if any(scores[winner] - score < .12 for i,score in enumerate(scores) if i != winner):
        return 0
    return winner


def check(cv, finder, image):
    scores = []
    for quarter in range(4):
        height, width = image.shape[:2]
        finder.setInputSize((width,height))
        _, faces = finder.detect(image)
        score = max((upright(row) for row in faces),default=0.) if faces is not None else 0.
        if quarter == 0 and score >= .78:
            return 0
        scores.append(score)
        if quarter != 3:
            image = cv.rotate(image,cv.ROTATE_90_CLOCKWISE)
    return suggest(scores)


def main():
    # The scanner receives only paths to local derivatives on a private pipe.
    # No identity features or stored name decisions enter this process.
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from recognition.pins import YUNET
    import cv2
    import numpy as np
    model = Path(sys.argv[1]) / 'face_detection_yunet_2023mar.onnx'
    if hashlib.sha256(model.read_bytes()).hexdigest() != YUNET:
        raise ValueError
    cv2.setNumThreads(1)
    finder = cv2.FaceDetectorYN.create(str(model),'',(320,320),.60,.30,100)
    for line in sys.stdin.buffer:
        try:
            image = cv2.imdecode(np.frombuffer(Path(json.loads(line)).read_bytes(),dtype=np.uint8),cv2.IMREAD_COLOR)
            scale = min(1.,480/max(image.shape[:2]))
            if scale < 1:
                image = cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
            result = check(cv2,finder,image)
        except (OSError,ValueError,AttributeError,cv2.error):
            result = -1
        print(result)


if __name__ == '__main__':
    main()
