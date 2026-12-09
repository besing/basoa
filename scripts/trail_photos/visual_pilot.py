"""Score cached pilot photos locally and write an HTML report of proposed decisions."""

import argparse
from collections import Counter
import csv
from html import escape
import json
import os
from pathlib import Path
import time

import numpy as np
import open_clip
from PIL import Image
import torch

PROMPTS = {
    "portrait": ("a close-up portrait of a person", "a selfie with a face filling the frame"),
    "posed group": ("a posed group photo at an event", "a group of people posing for the camera"),
    "residential interior": ("inside a house, hotel room, hostel dormitory, or hotel lobby",),
    "castle interior": ("inside a castle or palace, a stone stairwell, or an enclosed stone corridor",),
    "utility interior": ("an indoor office, classroom, or conference room",),
    "modern building": ("a photograph focused on a modern house or contemporary apartment building",
                        "a photograph of a modern concrete or glass office building"),
    "industrial building": ("a factory or industrial manufacturing complex",
                            "a large industrial warehouse or factory building"),
    "church detail": ("a close-up of a single statue, painting, or religious object in a church",
                      "a tight photograph of a church staircase, bell, or architectural detail"),
    "church interior": ("a wide view of the entire nave and ceiling inside a church",
                        "a wide architectural view of the full interior of a church or chapel"),
    "church exterior": ("an exterior view showing the whole church or chapel",
                        "a view of a historic church building in a village or landscape"),
    "street object": ("a close-up of a city bus stop shelter", "a close-up of a municipal trash bin"),
    "vehicle": ("a photograph focused on a parked car", "a close-up of a bus or motor vehicle"),
    "shop sign": ("a close-up of a commercial storefront sign", "a shop logo or advertising billboard"),
    "landscape": ("an outdoor mountain, lake, or forest landscape", "a scenic view of a hiking trail"),
    "hikers": ("hikers walking away on a trail", "people in the distance in a landscape"),
    "civic building": ("an exterior view of a town hall or municipal building",),
    "cemetery detail": ("a close photograph of a single grave or tombstone in a cemetery",),
    "village": ("an outdoor view of a village or historic building", "a scenic street in a village"),
    "cave": ("a natural cave chamber showing unbuilt rock walls and geological formations",
             "a natural cave mouth in a rocky cliff or mountainside"),
    "trail sign": ("a painted hiking route waymark on a rock or tree",
                   "a hiking trail signpost, cave entrance sign, or tree information sign in nature"),
    "wildlife": ("a wild animal, bird, or insect in its natural habitat", "a close-up of wild plants or flowers"),
}
REJECT = (
    "portrait", "posed group", "residential interior", "castle interior", "utility interior",
    "modern building", "industrial building", "church detail", "street object", "vehicle", "shop sign",
)
PREFERRED = {"landscape", "cave", "wildlife", "hikers", "church interior", "church exterior"}
PREFER_MARGIN = 0.01
VISUAL_POLICY = "prefer-church-v2"
MARGIN = 0.04


def is_monochrome(image):
    sample = image.copy()
    sample.thumbnail((512, 512))
    chroma = np.ptp(np.asarray(sample), axis=2)
    return np.count_nonzero(chroma > 3) <= chroma.size * 0.001


def classify(reject, keep, margin, monochrome):
    if monochrome:
        return "reject", "black and white"
    if margin >= MARGIN:
        return "reject", reject
    if margin > 0:
        return "downrank", reject
    if keep in PREFERRED and margin <= -PREFER_MARGIN:
        return "prefer", keep
    return "keep", keep



class VisualScorer:
    def __init__(self, root):
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(
            "ViT-B-32", pretrained=str(root / "openclip-model" / "model.safetensors"), device=self.device
        )
        self.model.eval()
        tokenize = open_clip.get_tokenizer("ViT-B-32")
        prompts = [prompt for group in PROMPTS.values() for prompt in group]
        with torch.no_grad():
            self.texts = self.model.encode_text(tokenize(prompts).to(self.device), normalize=True)

    @torch.inference_mode()
    def score(self, paths):
        images, monochrome = [], []
        for path in paths:
            with Image.open(path) as image:
                rgb = image.convert("RGB")
                monochrome.append(is_monochrome(rgb))
                images.append(self.preprocess(rgb))
        features = self.model.encode_image(torch.stack(images).to(self.device), normalize=True)
        prompt_scores = (features @ self.texts.T).split([len(group) for group in PROMPTS.values()], dim=1)
        scores = torch.stack([group.mean(dim=1) for group in prompt_scores], dim=1).cpu().tolist()
        decisions = []
        for values, grayscale in zip(scores, monochrome):
            by_label = dict(zip(PROMPTS, values))
            reject = max(REJECT, key=by_label.__getitem__)
            keep = max((label for label in PROMPTS if label not in REJECT), key=by_label.__getitem__)
            margin = by_label[reject] - by_label[keep]
            decision, reason = classify(reject, keep, margin, grayscale)
            decisions.append(dict(decision=decision, reason=reason, reject_label=reject,
                                  keep_label=keep, margin=margin))
        return decisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".local/trail-photos"))
    args = parser.parse_args()
    root = args.root
    report = root / "visual-pilot"
    report.mkdir(exist_ok=True)
    photos = {p["key"]: p for route in json.loads((root / "processed.json").read_text())
              for p in route["photos"]}
    scorer = VisualScorer(root)
    keys = list(photos)
    rows = []
    start = time.perf_counter()
    for offset in range(0, len(keys), 16):
        batch = keys[offset:offset + 16]
        decisions = scorer.score([root / "objects" / key for key in batch])
        rows.extend(dict(key=key, title=photos[key]["title"], **decision)
                    for key, decision in zip(batch, decisions))
    elapsed = time.perf_counter() - start
    counts = Counter(row["decision"] for row in rows)
    order = {"reject": 0, "downrank": 1, "prefer": 2, "keep": 3}
    rows.sort(key=lambda row: (order[row["decision"]], -row["margin"]))
    with (report / "scores.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    cards = []
    for row in rows:
        photo = photos[row["key"]]
        path = escape(os.path.relpath(root / "objects" / row["key"], report), quote=True)
        title = escape(row["title"].removeprefix("File:"))
        label = f'{row["reject_label"]} / {row["keep_label"]} · {row["margin"]:+.3f}'
        source = escape(photo["url"], quote=True)
        cards.append(f'<figure><a href="{source}"><img src="{path}" alt="{title}" loading="lazy"></a>'
                     f'<figcaption><strong>{row["decision"].capitalize()}</strong> · {row["reason"]}<br>{label}<br>{title}</figcaption></figure>')
    stats = (f'{len(rows)} photos · {counts["reject"]} reject · {counts["downrank"]} downrank · '
             f'{counts["prefer"]} prefer · {counts["keep"]} keep · {elapsed:.1f} seconds on {scorer.device}')
    (report / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<title>Trail photo visual pilot</title><style>body{font:16px system-ui;margin:2rem;color:#203027}'
        'main{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:1rem}'
        'figure{margin:0}img{width:100%;height:180px;object-fit:contain;background:#eef0ec}'
        'figcaption{overflow-wrap:anywhere}</style><h1>Trail photo visual pilot</h1>'
        f'<p>{stats}</p><p>Grouped by proposed decision. Only Prefer qualifies for selection. It includes natural scenes and wide views of churches.</p>'
        f'<main>{"".join(cards)}</main></html>'
    )
    print(stats)


if __name__ == "__main__":
    main()
