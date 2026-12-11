# AML-X Research Paper Package (`paper/`)

Everything needed to compile, verify, and reproduce tables/figures for the AML-X research paper.

## Contents

| Path | Description |
|---|---|
| `main.tex` | Complete IEEEtran two-column conference manuscript citing verified metrics, live confusion matrices, ablations, FraudGraph comparison, and high-DPI figures |
| `references.bib` | BibTeX bibliography covering IBM HI-Small, SAML-D, PaySim, XGBoost, Isolation Forest, One-Class SVM, OpenSanctions, ICIJ, Qwen2.5, FraudGraph, and Archify |
| `tables/live_scorecard.csv` | Live PostgreSQL 8-agent confusion matrix (`N = 154,917` active accounts, `268` positives) |
| `tables/heldout_benchmarks.csv` | 5-seed held-out XGBoost, Decision Fusion, and Anomaly Ensemble benchmarks |
| `tables/fraudgraph_comparison.csv` | Account-level precision, recall, F1, FPR, and flags vs FraudGraph and baselines |
| `../docs/architecture.svg` & `.png` | Archify-verified system architecture diagram (`1405x590` vector SVG, `1425x610` PNG) |
| `../docs/figures/fig1_model_comparison.*` | Precision/Recall/F1 + Combiner PR-AUC comparison (vector SVG + PNG) |
| `../docs/figures/fig2_typology_recall.*` | Per-typology recall across all 8 AML scenarios (vector SVG + PNG) |
| `../docs/figures/fig3_ablation_realism.*` | XGBoost feature ablation + Live Bank statistical realism scores (vector SVG + PNG) |
| `../docs/screenshots/01_*.png` .. `12_*.png` | Full-page 1440px Playwright captures of all 11 dashboard views + Decision Evidence drawer |
| `../ARCHITECTURE.md` & `../PROOF.md` | Full architecture specification, Archify code-analysis report, and empirical verification dossier |

## Building the PDF

**Overleaf (recommended):** Zip `paper/` together with `docs/` (preserving relative `../docs/...` paths, or flatten figures next to `main.tex`), upload to Overleaf, and compile with `pdfLaTeX` + `BibTeX`.

**Local TeX Live / MacTeX:**

```bash
cd paper
pdflatex main.tex
bibtex main
pdflatex main.tex
pdflatex main.tex
```

**Pandoc AST / citation check (when TeX is not installed):**

```bash
pandoc paper/main.tex --bibliography=paper/references.bib --citeproc -t html -o /tmp/paper_check.html
```
