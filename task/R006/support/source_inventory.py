"""Static local inventory for the Windows reviewer. No target imports or repository writes.
Usage: python -I source_inventory.py [path-to-ocr-without-neural-nets] > local_inventory.json
Do not publish the raw output. Read the identified code and license yourself.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

TARGET = "ocr-without-neural-nets"
SKIP = {".git",".venv","venv","node_modules","__pycache__",".cache",".idea",".vscode"}
CODE = {".py",".c",".cc",".cpp",".cxx",".hpp",".h",".rs",".go",".ts",".js",".java",".sh",".ps1",".jl",".m",".cu",".cs",".ipynb"}
MODEL = {".onnx",".tflite",".pt",".pth",".pkl",".joblib",".bin",".weights",".safetensors",".npz",".npy",".pb",".dat",".gguf"}
TERMS = {
 "external_dependency":r"\b(torch|jax|keras|cudnn|paddleocr|onnx(runtime)?|openvino|easyocr|tesseract|cv2\.dnn|tensorflow|transformers)\b",
 "segmentation":r"proj(ection)?|component|contour|segment|binariz|otsu|threshold|deskew|baseline|bounding",
 "representation":r"feature|glyph|stroke|zernike|hu_moment|skeleton|descriptor|template|render|font|histogram|hog\b",
 "assignment":r"correlat|similar|match|distance|beam|viterbi|dynamic.program|decode|candidate|align|confidence|margin",
 "assets_or_training":r"download|requests\.|https?://|trained|pretrain|fit\(|dataset|cache|lookup|weights",
 "benchmark":r"accuracy|metric|benchmark|ground.truth|\bcer\b|\bwer\b|edit_distance|evaluate|split\("
}
PATTERNS = {k:re.compile(v,re.I) for k,v in TERMS.items()}


def locate(root):
    if root:
        return root.resolve(strict=True)
    options = [Path(os.environ[k])/"Desktop"/TARGET for k in ("OneDriveCommercial","OneDrive","USERPROFILE") if os.environ.get(k)]
    if os.environ.get("USERPROFILE"):
        options.append(Path(os.environ["USERPROFILE"])/"OneDrive - Advanced Micro Devices Inc"/"Desktop"/TARGET)
    options = {p.resolve() for p in options if p.is_dir()}
    if len(options)!=1:
        raise SystemExit("Supply the exact local repository path. No unique synced directory.")
    return options.pop()


def inventory(root):
    if not root.is_dir() or not (root.name.lower()==TARGET or root.name.lower().startswith(TARGET+"-")):
        raise SystemExit("Check the source directory name. Select only the target repo.")
    report={"note":"Evidence index only. A regex hit does not establish runtime behavior.",
            "HEAD":None,"files":[],"skipped":[]}
    gitmeta=root/".git"
    if gitmeta.is_dir() and not gitmeta.is_symlink():
        try:
            head=subprocess.run(["git","--no-optional-locks","-C",str(root),"rev-parse","--verify","HEAD"],
                                 capture_output=True,timeout=10,text=True,check=True).stdout.strip()
            if re.fullmatch("[0-9a-f]{40,64}",head):
                report["HEAD"]=head
        except (OSError,subprocess.SubprocessError):
            report["git_status"]="HEAD unavailable"
    digest=hashlib.sha256()
    for parent,dirs,names in os.walk(root,followlinks=False):
        def safe(x):
            return not x.is_symlink() and not (getattr(x.lstat(),"st_file_attributes",0) & 0x400 and x.resolve()!=x.absolute()) and x.resolve().is_relative_to(root)
        dirs[:]=sorted(d for d in dirs if d not in SKIP and safe(Path(parent,d)))
        for name in sorted(names):
            path=Path(parent,name)
            ext=path.suffix.lower()
            key=path.relative_to(root).as_posix()
            label=name.lower()
            legal=label.startswith(("license","licence","copying","notice","copyright"))
            doc=label.startswith(("readme","requirements","pyproject","setup.","cargo.","cmakelists","makefile","package.json","environment."))
            if not (legal or doc or ext in CODE|MODEL|{".ttf",".otf",".ttc",".woff",".yaml",".toml",".md",".yml",".json",".txt"}):
                continue
            if not safe(path) or not path.is_file() or label.startswith(".env"):
                report["skipped"].append(key)
                continue
            size=path.stat().st_size
            item={"path":key,"bytes":size,"check_license":legal,"possible_asset":ext in MODEL}
            report["files"].append(item)
            if size>4_000_000 or ext in MODEL or ext in {".ttf",".otf",".ttc",".woff"}:
                item["inspection"]="metadata_only"
                continue
            raw=path.read_bytes()
            item["sha256"]=hashlib.sha256(raw).hexdigest()
            digest.update((key+"\0"+item["sha256"]+"\n").encode())
            try:
                source=raw.decode("utf-8-sig")
            except UnicodeError:
                item["inspection"]="not_utf8"
                continue
            if ext==".py":
                try:
                    tree=ast.parse(source)
                    item["symbols"]=[(x.name,x.lineno,x.end_lineno) for x in ast.walk(tree) if isinstance(x,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef))]
                except (SyntaxError,ValueError,RecursionError):
                    item["inspection"]="parse_failed"
            if ext in CODE or doc or legal:
                item["candidate_lines"]={}
                for k,pattern in PATTERNS.items():
                    found=[i for i,line in enumerate(source.splitlines(),1) if pattern.search(line)]
                    if found:
                        item["candidate_lines"][k]={"count":len(found),"first_lines":found[:20]}
    report["indexed_files_digest"]=digest.hexdigest()
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",nargs="?",type=Path)
    a=p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(inventory(locate(a.root)),ensure_ascii=True,indent=2))
