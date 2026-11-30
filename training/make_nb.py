"""Builds train_floating_bottles.ipynb (run: python make_nb.py). The code cells are
also importable for a local test: CELLS[name] holds each cell's source."""
import json

CELLS = {}
ORDER = []


def md(s):
    ORDER.append(("markdown", s.strip("\n")))


def code(name, s):
    CELLS[name] = s.strip("\n")
    ORDER.append(("code", CELLS[name]))


md("""
# VARUNA: floating-bottle detector (Google Colab)

Trains a small, fast YOLO model that finds **plastic floating or half-sunk in water, seen from the boat's side view**,
and exports it in the exact format the VARUNA app loads: `floating.onnx` + `floating.json`.

**Steps**
1. Runtime > Change runtime type > **T4 GPU** > Save.
2. (Optional, best results) set `MY_DATA_ZIP` in the first cell to a zip of your own labelled pool photos on Google Drive.
3. Runtime > **Run all**. About 1.5-2.5 h. At the end two files download: `floating.onnx`, `floating.json`.

The model learns 2 classes; the boat goes for both:
- `plastic bottle`: every label with "bottle" in its name
- `floating plastic`: every other waste / litter / plastic label (vegetation, wood, animals, people, boats are dropped)

**Data**
- **SEANOE Floating Marine Litter** (CC BY 4.0): ~5,500 photos from a camera on an unmanned boat, the same view as VARUNA. Downloaded by the notebook (2.3 GB).
- **Your own pool photos** (optional): a zip of labelled images in YOLO, Pascal VOC, COCO or CSV format (e.g. exported from Roboflow or CVAT). 100-300 photos of your bottles floating, lying sideways and half under water, from the boat camera, help the most.
""")

code("settings", r'''
# ---------------- settings ----------------
MODEL = "yolo11n.pt"   # n = fast (about 3x faster than the app's current model). "yolo11s.pt" = more accurate, slower.
EPOCHS = 80            # ~1-2 h on a T4. Lower it if your Colab time is short (40 is still useful).
IMGSZ = 640            # keep 640: the app feeds the model 640 x 640
USE_SEANOE = True
SEANOE_URL = "https://www.seanoe.org/data/00950/106148/data/119295.zip"   # SEANOE FML v1, 2.3 GB, CC BY 4.0
MY_DATA_ZIP = ""       # e.g. "/content/drive/MyDrive/varuna_pool.zip"  (optional)
MY_DATA_REPEAT = 3     # your own photos are used this many times in training (they match the real boat best)
ROOT_DIR = "/content/varuna"
''')

code("setup", r'''
import subprocess, sys
try:
    import ultralytics  # noqa: F401
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "-q", "install", "ultralytics"], check=True)
import os, csv, json, random, shutil, zipfile, xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image
ROOT = Path(ROOT_DIR); RAW = ROOT / "raw"; DS = ROOT / "dataset"
RAW.mkdir(parents=True, exist_ok=True)
if MY_DATA_ZIP.startswith("/content/drive"):
    from google.colab import drive
    drive.mount("/content/drive")
print("ready")
''')

code("download", r'''
def unzip(zp, to):
    """Unpack a zip (and any zips inside it)."""
    to = Path(to); to.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zp) as z:
        z.extractall(to)
    for inner in list(to.rglob("*.zip")):
        unzip(inner, inner.with_suffix("")); inner.unlink()

if USE_SEANOE and not (RAW / "seanoe").exists():
    zp = ROOT / "seanoe.zip"
    if not zp.exists():
        print("downloading SEANOE (2.3 GB, a few minutes)...")
        subprocess.run(["wget", "-q", "-O", str(zp), SEANOE_URL], check=True)
    unzip(zp, RAW / "seanoe"); zp.unlink()
if MY_DATA_ZIP:
    if not Path(MY_DATA_ZIP).exists():
        raise FileNotFoundError(f"MY_DATA_ZIP not found: {MY_DATA_ZIP}")
    if not (RAW / "mine").exists():
        unzip(MY_DATA_ZIP, RAW / "mine")

for d in sorted(RAW.iterdir()):
    exts = {}
    for p in d.rglob("*"):
        if p.is_file():
            exts[p.suffix.lower()] = exts.get(p.suffix.lower(), 0) + 1
    print(d.name, "files by type:", dict(sorted(exts.items(), key=lambda kv: -kv[1])[:8]))
''')

code("read", r'''
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
DROP = ("veget", "plant", "leaf", "leaves", "grass", "branch", "wood", "tree", "boat", "ship", "person", "people",
        "human", "bird", "animal", "fish", "algae", "foam", "reflect", "background")

def our_class(name):
    """0 = plastic bottle, 1 = floating plastic, None = not plastic (dropped)."""
    n = str(name).lower()
    if any(d in n for d in DROP):
        return None
    return 0 if "bottle" in n else 1

def clamp_box(cx, cy, w, h):
    x1, y1 = max(0.0, cx - w / 2), max(0.0, cy - h / 2)
    x2, y2 = min(1.0, cx + w / 2), min(1.0, cy + h / 2)
    if x2 - x1 < 1e-4 or y2 - y1 < 1e-4:
        return None
    return ((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1)

def image_size(p):
    with Image.open(p) as im:
        return im.size

def yolo_names(folder):
    try:
        import yaml
    except ImportError:
        yaml = None
    if yaml:
        for y in folder.rglob("*.yaml"):
            try:
                d = yaml.safe_load(open(y)) or {}
            except Exception:
                continue
            nm = d.get("names") if isinstance(d, dict) else None
            if isinstance(nm, dict):
                nm = [nm[k] for k in sorted(nm)]
            if nm:
                return list(nm)
    for c in folder.rglob("classes.txt"):
        return [l.strip() for l in open(c) if l.strip()]
    for c in folder.rglob("*.names"):
        return [l.strip() for l in open(c) if l.strip()]
    return None

def read_coco(folder, imgs):
    out = {}
    for j in folder.rglob("*.json"):
        try:
            d = json.load(open(j))
        except Exception:
            continue
        if not (isinstance(d, dict) and "annotations" in d and "images" in d):
            continue
        cats = {c["id"]: c["name"] for c in d.get("categories", [])}
        info = {i["id"]: i for i in d["images"]}
        for i in d["images"]:
            p = imgs.get(Path(i["file_name"]).stem)
            if p is not None:
                out.setdefault(p, [])
        for a in d["annotations"]:
            i = info.get(a.get("image_id")); k = our_class(cats.get(a.get("category_id"), ""))
            if i is None or k is None or "bbox" not in a:
                continue
            p = imgs.get(Path(i["file_name"]).stem)
            if p is None:
                continue
            W, H = i.get("width"), i.get("height")
            if not W or not H:
                W, H = image_size(p)
            x, y, w, h = a["bbox"]
            b = clamp_box((x + w / 2) / W, (y + h / 2) / H, w / W, h / H)
            if b:
                out[p].append((k, *b))
    return out

def read_voc(folder, imgs):
    out = {}
    for x in folder.rglob("*.xml"):
        try:
            r = ET.parse(x).getroot()
        except Exception:
            continue
        if r.tag != "annotation":
            continue
        p = imgs.get(Path(r.findtext("filename") or x.stem).stem) or imgs.get(x.stem)
        if p is None:
            continue
        try:
            W = float(r.findtext("size/width") or 0); H = float(r.findtext("size/height") or 0)
        except ValueError:
            W = H = 0
        if not W or not H:
            W, H = image_size(p)
        bs = []
        for o in r.findall("object"):
            k = our_class(o.findtext("name")); bb = o.find("bndbox")
            if k is None or bb is None:
                continue
            try:
                x1, y1, x2, y2 = (float(bb.findtext(t)) for t in ("xmin", "ymin", "xmax", "ymax"))
            except (TypeError, ValueError):
                continue
            b = clamp_box((x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H)
            if b:
                bs.append((k, *b))
        out[p] = bs
    return out

def read_csv_boxes(folder, imgs):
    """CSV with one row per box: a file-name column, xmin/ymin/xmax/ymax (or x,y,w,h) and a class column."""
    out = {}
    for c in folder.rglob("*.csv"):
        try:
            rows = list(csv.DictReader(open(c, newline="", encoding="utf-8-sig")))
        except Exception:
            continue
        if not rows:
            continue
        keys = {k.lower().strip(): k for k in rows[0].keys() if k}
        fk = next((keys[k] for k in ("filename", "file_name", "image", "image_name", "img", "file", "image_id") if k in keys), None)
        ck = next((keys[k] for k in ("class", "label", "category", "class_name", "name", "category_name") if k in keys), None)
        corners = all(k in keys for k in ("xmin", "ymin", "xmax", "ymax"))
        xywh = all(k in keys for k in ("x", "y", "width", "height"))
        if not fk or not (corners or xywh):
            continue
        for r in rows:
            p = imgs.get(Path(str(r[fk])).stem)
            if p is None:
                continue
            k = our_class(r[ck]) if ck else 1
            out.setdefault(p, [])
            if k is None:
                continue
            try:
                W, H = image_size(p)
                if corners:
                    x1, y1, x2, y2 = (float(r[keys[t]]) for t in ("xmin", "ymin", "xmax", "ymax"))
                else:
                    x1, y1 = float(r[keys["x"]]), float(r[keys["y"]])
                    x2, y2 = x1 + float(r[keys["width"]]), y1 + float(r[keys["height"]])
            except (TypeError, ValueError):
                continue
            if max(x1, y1, x2, y2) <= 1.0:          # already 0..1
                W = H = 1.0
            b = clamp_box((x1 + x2) / 2 / W, (y1 + y2) / 2 / H, (x2 - x1) / W, (y2 - y1) / H)
            if b:
                out[p].append((k, *b))
    return out

def read_yolo(folder, imgs):
    out = {}
    names = yolo_names(folder)
    txts = {t.stem: t for t in folder.rglob("*.txt") if t.name not in ("classes.txt", "README.txt", "readme.txt")}
    for stem, p in imgs.items():
        t = txts.get(stem)
        if t is None:
            continue
        bs = []
        for line in open(t, errors="ignore"):
            v = line.split()
            if len(v) < 5:
                continue
            try:
                c = int(float(v[0])); cx, cy, w, h = map(float, v[1:5])
            except ValueError:
                continue
            k = our_class(names[c] if names and 0 <= c < len(names) else "plastic")
            b = clamp_box(cx, cy, w, h) if k is not None else None
            if b:
                bs.append((k, *b))
        out[p] = bs
    return out

def collect(folder):
    imgs = {}
    for p in folder.rglob("*"):
        if p.is_file() and p.suffix.lower() in IMG_EXT and "__MACOSX" not in p.parts:
            imgs.setdefault(p.stem, p)
    for fmt, fn in (("COCO json", read_coco), ("Pascal VOC xml", read_voc), ("YOLO txt", read_yolo), ("CSV", read_csv_boxes)):
        out = fn(folder, imgs)
        if out and sum(len(b) for b in out.values()):
            return list(out.items()), fmt, len(imgs)
    return [], "no labels found", len(imgs)

SOURCES = []
for name in ("seanoe", "mine"):
    f = RAW / name
    if not f.exists():
        continue
    items, fmt, n_img = collect(f)
    nb = [0, 0]
    for _, bs in items:
        for b in bs:
            nb[b[0]] += 1
    print(f"{name}: {n_img} images found, {len(items)} labelled ({fmt}): {nb[0]} bottles, {nb[1]} other floating plastic")
    if items:
        SOURCES.append((name, items))
if not SOURCES:
    raise SystemExit("No labelled images were found. Send Claude the 'files by type' lines printed above.")
''')

code("write", r'''
random.seed(0)
if DS.exists():
    shutil.rmtree(DS)
for sp in ("train", "val"):
    (DS / sp / "images").mkdir(parents=True); (DS / sp / "labels").mkdir(parents=True)

def put(split, stem, p, boxes):
    ext = p.suffix.lower() if p.suffix.lower() in IMG_EXT else ".jpg"
    shutil.copy(p, DS / split / "images" / (stem + ext))
    with open(DS / split / "labels" / (stem + ".txt"), "w") as f:
        for k, cx, cy, w, h in boxes:
            f.write(f"{k} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}\n")

count = {"train": 0, "val": 0}
for name, items in SOURCES:
    items = sorted(items, key=lambda it: str(it[0]))
    random.shuffle(items)
    n_val = max(1, round(len(items) * (0.2 if name == "mine" else 0.1)))
    for i, (p, boxes) in enumerate(items):
        stem = f"{name}_{i:05d}"
        if i < n_val:
            put("val", stem, p, boxes); count["val"] += 1
        else:
            for r in range(MY_DATA_REPEAT if name == "mine" else 1):
                put("train", f"{stem}_{r}", p, boxes); count["train"] += 1
NAMES = ["plastic bottle", "floating plastic"]
(DS / "data.yaml").write_text(f"path: {DS}\ntrain: train/images\nval: val/images\nnames:\n  0: {NAMES[0]}\n  1: {NAMES[1]}\n")
print("dataset:", count)
''')

md("""
## Train
Augmentation for water: colour / brightness (sun, murky water, glare), small tilts (waves), left-right flips,
scale (far and near bottles) and mosaic. Half-sunk bottles are learned from the labelled photos themselves,
which is why your own pool photos help most.
""")

code("train", r'''
from ultralytics import YOLO
model = YOLO(MODEL)
model.train(data=str(DS / "data.yaml"), epochs=EPOCHS, imgsz=IMGSZ, batch=16, patience=20, workers=2,
            hsv_h=0.02, hsv_s=0.7, hsv_v=0.5, degrees=5, translate=0.1, scale=0.6, fliplr=0.5,
            mosaic=1.0, close_mosaic=10, project="/content/runs", name="floating", exist_ok=True, plots=False)
''')

code("export", r'''
import numpy as np
from ultralytics import YOLO
best_pt = Path(str(getattr(getattr(globals().get("model"), "trainer", None), "best", "") or "/content/runs/floating/weights/best.pt"))
if not best_pt.exists():
    found = sorted(Path("/content").rglob("best.pt"), key=lambda q: q.stat().st_mtime)
    if not found:
        raise FileNotFoundError("best.pt not found - did the Train cell finish?")
    best_pt = found[-1]
print("using", best_pt)
best = YOLO(str(best_pt))
m = best.val(data=str(DS / "data.yaml"), imgsz=IMGSZ, split="val", plots=False)
conf = 0.25
try:
    f1 = np.asarray(m.box.f1_curve).mean(0)
    conf = float(np.linspace(0, 1, len(f1))[int(f1.argmax())])
except Exception as e:
    print("F1 curve not available, using 0.25:", e)
conf = round(max(0.15, min(0.5, conf)), 3)
per = {}
for j, ci in enumerate(getattr(m.box, "ap_class_index", range(len(NAMES)))):
    ci = int(ci)
    try:
        per[NAMES[ci]] = {"precision": round(float(m.box.p[j]), 4), "recall": round(float(m.box.r[j]), 4),
                          "map50": round(float(m.box.ap50[j]), 4)}
    except Exception:
        pass
print("app confidence:", conf, "| mAP50:", round(float(m.box.map50), 4), per)

onnx_path = best.export(format="onnx", imgsz=IMGSZ, opset=17, simplify=True, dynamic=False, half=False)
OUT = Path("/content/out"); OUT.mkdir(exist_ok=True)
shutil.copy(onnx_path, OUT / "floating.onnx")
meta = {
    "model": f"{MODEL.replace('.pt', '')} trained on floating plastic (SEANOE FML{' + own pool photos' if MY_DATA_ZIP else ''})",
    "imgsz": IMGSZ, "names": NAMES, "target_class_ids": [0, 1], "recommended_conf": conf,
    "output_layout": "[1, 4+nc, N]: cx,cy,w,h then one score per class; no NMS inside",
    "metrics": {"split": "val", "map50_all": round(float(m.box.map50), 4), "per_class": per},
    "data_credit": "Floating Marine Litter dataset, SEANOE (CC BY 4.0)",
}
(OUT / "floating.json").write_text(json.dumps(meta, indent=2))

try:
    import onnxruntime as ort  # check the file the app will load
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "-q", "install", "onnxruntime"], check=True)
    import onnxruntime as ort
s = ort.InferenceSession(str(OUT / "floating.onnx"), providers=["CPUExecutionProvider"])
shape_in, shape_out = s.get_inputs()[0].shape, s.get_outputs()[0].shape
print("ONNX input", shape_in, "output", shape_out)
assert list(shape_in) == [1, 3, IMGSZ, IMGSZ] and shape_out[1] == 4 + len(NAMES), "unexpected ONNX shape"
print("OK: floating.onnx + floating.json are ready")
''')

md("""
## Download and bring it to VARUNA
The next cell downloads both files. On the laptop put them in `varuna-gcs\\public\\models\\` (next to `plastic.onnx`),
then tell Claude "install the new model" (or run `npm run desktop:update -- -NoBump`).
The Boat tab uses `floating` automatically when it's there, and the old model when it isn't.
""")

code("download_out", r'''
from google.colab import files
files.download("/content/out/floating.onnx")
files.download("/content/out/floating.json")
''')

if __name__ == "__main__":
    cells = []
    for kind, src in ORDER:
        c = {"cell_type": kind, "metadata": {}, "source": src.splitlines(True)}
        if kind == "code":
            c.update(execution_count=None, outputs=[])
        cells.append(c)
    nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4"},
                                       "kernelspec": {"display_name": "Python 3", "name": "python3"}},
          "nbformat": 4, "nbformat_minor": 0}
    with open("train_floating_bottles.ipynb", "w", encoding="utf-8") as f:
        json.dump(nb, f, indent=1)
    print("written train_floating_bottles.ipynb")
