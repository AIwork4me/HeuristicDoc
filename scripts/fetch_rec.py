"""Acquire the official ONNX line specialist and its own ordered dictionary."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import urlopen

REPO = "PaddlePaddle/PP-OCRv5_mobile_rec_onnx"
REV = "ed152b8b495f84de93cda5709d768548a9127622"
MODEL = "da72dc72ca4dc220df0dfde68c1dedc31c58d3e76a25871122e5056227d50092"


def download(name):
    url = f"https://huggingface.co/{REPO}/resolve/{REV}/{name}"
    with urlopen(url, timeout=120) as conn:
        data = conn.read(32000001)
    if not 0 < len(data) <= 32000000:
        raise ValueError("Download size out of range")
    return data


def dictionary(raw):
    import yaml
    # Use the literal representation, e.g. a symbol like 0 is a character, not an int.
    cfg = yaml.load(raw.decode("utf-8"), Loader=yaml.BaseLoader)
    if cfg["Global"]["model_name"] != "PP-OCRv5_mobile_rec":
        raise ValueError("Unexpected release")
    if cfg["PostProcess"]["name"] != "CTCLabelDecode":
        raise ValueError("Wrong decoder")
    chars = cfg["PostProcess"]["character_dict"]
    if (not isinstance(chars,list) or len(chars)!=18383 or chars[1:5]!=list("一乙二十")
            or not all(isinstance(c,str) and c and "\n" not in c and "\r" not in c for c in chars)):
        raise ValueError("Unexpected character dictionary. Compare with ppocrv5_dict.txt before use.")
    return ("\n".join(chars)+"\n").encode()


def fetch(out):
    if out.exists():
        raise FileExistsError("Specify an unused directory. No files were overwritten.")
    model = download("inference.onnx")
    if sha256(model).hexdigest()!=MODEL:
        raise ValueError("Model digest differs from the official ONNX file")
    yml = download("inference.yml")
    data = dictionary(yml)
    info = {"repo":REPO, "revision":REV, "model_sha256":MODEL,
            "config_sha256":sha256(yml).hexdigest(),"charset_sha256":sha256(data).hexdigest()}
    out.mkdir(parents=True)
    (out/"inference.onnx").write_bytes(model)
    (out/"inference.yml").write_bytes(yml)
    (out/"ppocrv5_dict.txt").write_bytes(data)
    (out/"model.json").write_text(json.dumps(info,indent=2),encoding="utf8")
    return info


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=Path("models/ocrv5"))
    print(json.dumps(fetch(p.parse_args().out),indent=2))
