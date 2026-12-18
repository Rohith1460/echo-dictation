"""Train a cleanup model for Echo from your own examples.
Usage: python training/train.py pairs.jsonl [--epochs 3]
Each line of the file: {"raw": "what was said", "clean": "what should be typed"}"""
import argparse, json, random
from pathlib import Path

import torch
from ctranslate2.converters import TransformersConverter
from transformers import AutoTokenizer, T5ForConditionalGeneration

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "clean: "          # phraser/engine.py puts the same words in front of what you say


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pairs")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--base", default="t5-small")
    ap.add_argument("--out", default=ROOT / "models")
    a = ap.parse_args()

    rows = [json.loads(line) for line in open(a.pairs, encoding="utf-8") if line.strip()]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(a.base)
    model = T5ForConditionalGeneration.from_pretrained(a.base).to(device).train()
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr)

    for epoch in range(a.epochs):
        random.shuffle(rows)
        total = 0.0
        for i in range(0, len(rows), a.batch):
            batch = rows[i:i + a.batch]
            x = tok([PREFIX + r["raw"] for r in batch], max_length=160, truncation=True, padding=True, return_tensors="pt").to(device)
            y = tok([r["clean"] for r in batch], max_length=160, truncation=True, padding=True, return_tensors="pt").input_ids.to(device)
            y[y == tok.pad_token_id] = -100
            loss = model(**x, labels=y).loss
            loss.backward()
            opt.step()
            opt.zero_grad()
            total += loss.item() * len(batch)
        print(f"epoch {epoch + 1}/{a.epochs}  loss {total / len(rows):.4f}", flush=True)

    out = Path(a.out)
    model.save_pretrained(out / "phraser-t5")
    tok.save_pretrained(out / "phraser-t5")
    TransformersConverter(str(out / "phraser-t5")).convert(str(out / "phraser-t5-ct2"), quantization="int8", force=True)
    print(f"saved to {out / 'phraser-t5-ct2'}. Restart Echo to use it.")


if __name__ == "__main__":
    main()
