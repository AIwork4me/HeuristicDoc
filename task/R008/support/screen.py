"""R008 frozen *input* buckets. No OCR, classifier, transcripts or identifiers.
Pass contiguous uint8 grayscale pixels (row-major bytes) from the real hand-off.
Returns a visual proxy, NOT ground truth, a recognition result, or a safe route.
"""
from dataclasses import dataclass

CODES = ("C1","C2","C3","C4","C5","C6")
LABELS = ("body", "heading", "caption", "folio", "header", "footer", "display_math")

@dataclass(frozen=True)
class Screen:
    code: str
    reason: str
    bands: int = 0

def _bands(mask, w, h):
    # Count horizontal runs of foreground with a one-row bridge.
    active = [y for y in range(h)
              if mask.count(b"\x01", y*w, (y+1)*w) >= max(2, (w+499)//500)]
    runs = []
    for y in active:
        if not runs or y-runs[-1][1] > 2:
            runs.append([y,y])
        else:
            runs[-1][1] = y
    return [b-a+1 for a,b in runs]

def classify(*, label, scheduled, pixels, w, h):
    """No **kwargs: forbid hidden side inputs. None is unknown, not a negative."""
    if scheduled is False:
        return Screen("OTHER","not_scheduled")
    if scheduled is not True or label is None or label == "unknown":
        return Screen("UNKNOWN","precall_unknown")
    if label not in LABELS:
        if label == "other":
            return Screen("OTHER","out_of_scope")
        raise ValueError("map the pre-call label before screening")
    if type(w) is not int or type(h) is not int or min(w,h) < 1:
        return Screen("UNKNOWN","size_unknown")
    if not isinstance(pixels,bytes) or len(pixels)!=w*h:
        return Screen("UNKNOWN","pixel_evidence")
    if (min(w,h)<8 or h>1024 or w>4096 or w*2<h or w>40*h):
        return Screen("OTHER","geometry")
    pmin,pmax=min(pixels),max(pixels)
    if pmax-pmin<48:
        return Screen("OTHER","contrast")
    threshold=(pmin+pmax)//2
    mask=pixels.translate(bytes([1])*(threshold+1)+bytes(255-threshold))
    ink=mask.count(b"\x01")
    if not 3*w*h<=1000*ink<=500*w*h:
        return Screen("OTHER","ink")
    bands=_bands(mask,w,h)
    n=len(bands)
    if not n or n>4 or min(bands)<3:
        return Screen("OTHER","band_shape",n)
    if n==1:
        if label=="body":
            return Screen("C1" if w<=8*h else "C2","body_one",n)
        if label in ("heading","caption"):
            return Screen("C3","heading_caption",n)
        if label in ("folio","header","footer"):
            return Screen("C4","page_furniture",n)
        if label=="display_math":
            return Screen("C6","math_one",n)
    if label=="body" and 2<=n<=4:
        return Screen("C5","body_few",n)
    return Screen("OTHER","not_target",n)
