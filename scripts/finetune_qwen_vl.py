"""Monthly LoRA fine-tune of a small Qwen-VL on human-verified documents.

    uv run docflow-train data/train_2026_11                    # export corrections
    uv run --group train python scripts/finetune_qwen_vl.py data/train_2026_11 \
        --base Qwen/Qwen3-VL-2B-Instruct --out models/docflow-2b-2026-11
    # serve the merged model with vLLM, then gate it:
    uv run python eval/run_eval.py --dataset jsonl:data/train_2026_11/val.jsonl \
        --systems vlm --base-url http://localhost:8001/v1 --model models/docflow-2b-2026-11

Promote the candidate to tier 0 only if it matches or beats the current tier 0 on the
held-out set (field F1 and STP precision). A fine-tuned 2-4B model that handles your
own vendors' layouts lets you drop the bigger tier for most documents: that is where
the cost reduction comes from.

Needs one GPU with ~24 GB for 2B/4B LoRA in bf16. Loss is computed on the assistant
JSON only (prompt and image tokens are masked).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor, Trainer, TrainingArguments


def load(path: Path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def to_chat(rec):
    sys_msg, user, asst = rec["messages"]
    content = [{"type": "image"} for _ in rec["images"]] + [{"type": "text", "text": user["content"].replace("<image>", "")}]
    return [
        {"role": "system", "content": [{"type": "text", "text": sys_msg["content"]}]},
        {"role": "user", "content": content},
        {"role": "assistant", "content": [{"type": "text", "text": asst["content"]}]},
    ]


class Collator:
    def __init__(self, processor, max_side):
        self.p, self.max_side = processor, max_side

    def __call__(self, batch):
        texts, images, prompt_lens = [], [], []
        for rec in batch:
            chat = to_chat(rec)
            imgs = []
            for p in rec["images"]:
                im = Image.open(p).convert("RGB")
                im.thumbnail((self.max_side, self.max_side))
                imgs.append(im)
            full = self.p.apply_chat_template(chat, tokenize=False)
            prompt = self.p.apply_chat_template(chat[:-1], tokenize=False, add_generation_prompt=True)
            texts.append(full)
            images.append(imgs)
            prompt_lens.append(len(self.p(text=[prompt], images=[imgs], return_tensors="pt")["input_ids"][0]))
        enc = self.p(text=texts, images=images, return_tensors="pt", padding=True)
        labels = enc["input_ids"].clone()
        for i, n in enumerate(prompt_lens):
            labels[i, :n] = -100  # learn only the JSON answer
        labels[enc["attention_mask"] == 0] = -100
        enc["labels"] = labels
        return enc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("--base", default="Qwen/Qwen3-VL-2B-Instruct")
    ap.add_argument("--out", type=Path, default=Path("models/docflow-ft"))
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--max-side", type=int, default=1280)
    a = ap.parse_args()

    processor = AutoProcessor.from_pretrained(a.base)
    model = AutoModelForImageTextToText.from_pretrained(a.base, torch_dtype=torch.bfloat16, device_map="auto")
    model = get_peft_model(model, LoraConfig(
        r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    ))
    model.print_trainable_parameters()

    train, val = load(a.data / "train.jsonl"), load(a.data / "val.jsonl")
    args = TrainingArguments(
        output_dir=str(a.out / "ckpt"), num_train_epochs=a.epochs, learning_rate=a.lr,
        per_device_train_batch_size=1, gradient_accumulation_steps=8, bf16=True,
        logging_steps=10, eval_strategy="epoch" if val else "no", save_strategy="epoch",
        lr_scheduler_type="cosine", warmup_ratio=0.05, gradient_checkpointing=True,
        remove_unused_columns=False, report_to=[],
    )
    Trainer(model=model, args=args, train_dataset=train, eval_dataset=val or None,
            data_collator=Collator(processor, a.max_side)).train()

    merged = model.merge_and_unload()
    merged.save_pretrained(a.out)
    processor.save_pretrained(a.out)
    print(f"saved merged model to {a.out}; serve with: vllm serve {a.out} --port 8001")


if __name__ == "__main__":
    main()
