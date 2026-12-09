# Tibetan spelling correction

Training and data preparation for Tibetan (`source` → `target`).
Started from [TiSpell](https://arxiv.org/abs/2505.08037); the dataset and
training setup here are ours.

> **Annotation platform (TiSpell v2).** The multi-annotator review backend that
> turns this model's output into labeled data lives in [`tispell/`](tispell/).
> See [`tispell/README.md`](tispell/README.md) to run it and its tests.


## Dataset

Pairs are built from two sources and combined, then split so pages/documents
don't leak across train/val/test:

- **Real OCR** — manuscript pages transcribed by annotators. Targets follow the
  page, so they are not always dictionary-correct Tibetan.
- **Synthetic** — clean source text (e.g. BoCorpus, news) corrupted on purpose
  so the target is known.

Each split contains both **differing** pairs (`source != target`) and
**identical** pairs (`source == target`, kept so the model learns to leave
correct text alone). Exact counts vary by dataset version — check the
dataset's own metadata/README on the Hub for the current split sizes.

The pair CSVs are **not in this git repo**. Pass `--data_path` to a folder
with `differing_pairs.csv` and `identical_pairs.csv`, or pull the current
dataset from the Hub.

## Model

Default training is **semi-mask**: character and syllable heads, logits summed.
We also tried a copy gate; on our test set it scored lower on correction F1
than semi-mask. Use `--copy_gate` only if you want to reproduce that ablation.

## Layout

```
train.py / infer.py / option.py / metrics.py
model/tispell_roberta.py
dataloader/ocr_pairs.py

scripts/prepare_tispell_data/   # annotator pages → pair CSVs
scripts/data_prep/              # synthetic corrupt + merge + split
scripts/eval/                   # scoring scripts (CSC edit-level F1, sentence-level F1)
```

## Data preparation

```bash
# 1. Real pairs from annotation pages
python3 scripts/prepare_tispell_data/run_pipeline.py \
  --input_dir dataset/ocr_annotation/raw \
  --out_dir dataset/ocr_annotation/exports

# 2. Synthetic pairs
python3 scripts/data_prep/generate_combined.py \
  --bocorpus ../BoCorpus/bo_corpus.parquet \
  --news ../news_data \
  --tispell_corrupt scripts/data_prep/tispell_corrupt \
  --hunspell_dic ../hunspell-bo/bo \
  --out combined_pairs.csv

# 3. Merge real + synthetic
python3 scripts/data_prep/merge_real_v2.py \
  --synthetic combined_pairs.csv \
  --real dataset/ocr_annotation/exports_v2/differing_pairs.csv \
  --tispell_corrupt scripts/data_prep/tispell_corrupt \
  --hunspell_dic ../hunspell-bo/bo \
  --out combined_all.csv

# 4. Split (group by document so pages do not leak across train/test)
python3 scripts/data_prep/split_dataset_v3.py \
  --input combined_all.csv --outdir pairs_out
```

## Train

```bash
# Linux + CUDA pin. On a Mac: requirements_mac.txt, install torch yourself.
pip install -r requirements.txt

python3 train.py \
  --data_path ../pairs_out \
  --model_name openpecha/tibetan_RoBERTa_S_e3
```

## Evaluation

Two metrics are used, and they are **not interchangeable**:

- **Edit-level correction F1** (`scripts/eval/eval_csc.py`) — scores individual
  character/syllable positions, giving partial credit for partially-correct
  sentences. More forgiving; not directly comparable to most published CSC
  benchmarks.
- **Sentence-level F1** (`scripts/eval/sentence_level_f1.py`) — SIGHAN-style:
  a sentence only counts as correct if the *entire* sentence matches exactly,
  and any wrong edit counts as a false positive. This is the metric
  comparable to published Chinese CSC and English GEC numbers.

Report both, and always report **real** and **synthetic** slices separately, 
synthetic performance reflects how well the model has learned the corruption
generator, not necessarily how well it performs on genuine OCR errors.

## Upstream

```
@misc{liu2025tispellsemimaskedmethodologytibetan,
  title={TiSpell: A Semi-Masked Methodology for Tibetan Spelling Correction covering Multi-Level Error with Data Augmentation},
  author={Yutong Liu and Feng Xiao and Ziyue Zhang and Yongbin Yu and Cheng Huang and Fan Gao and Xiangxiang Wang and Ma-bao Ban and Manping Fan and Thupten Tsering and Gadeng Luosang and Renzeng Duojie and Nyima Tashi},
  year={2025},
  eprint={2505.08037},
  archivePrefix={arXiv},
  url={https://arxiv.org/abs/2505.08037}
}
```
