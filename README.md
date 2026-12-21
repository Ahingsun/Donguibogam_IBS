# Donguibogam IBS: text-based prioritization of herbs and formulas

Analysis code and curated input tables for Lee I.-S. et al., "A traditional medicine text-based algorithm for prioritizing candidate herbs and prescriptions for Irritable Bowel Syndrome-related bowel symptoms" (revised manuscript, Scientific Reports). The results reported in the article were produced with the version tagged R2.

## Contents

- `run_all.py` runs the passage screening and exclusion filter, reads the adjudication record, and computes the herb index, the formula scores, the acupoint summary and the sensitivity analyses.
- `run_d2.py` analyzes the independent rating (agreement, precision and recall).
- `src/` holds the modules both scripts use.
- `config.json` holds the parameters, weights and random seeds.
- `data/` holds the curated input tables, with their terms in the Chinese characters of Donguibogam: the screening dictionary with term weights and Rome V domains, the exclusion terms, the herb alias dictionary, the Latin names, the efficacy axes with their trigger terms, the axis–pattern map, the pattern terms, the meridian sources, the acupoint names with WHO codes, the guideline acupoints and the decisions on acupoint statements. `data/old_analysis/` holds the decisions and herb ranking of the originally submitted analysis, without passage text, for the comparison with it.
- `decisions/adjudication_record.csv` gives the decision, codes, Rome associations and bowel habit of every candidate unit, without its text.
- `decisions/ai_proposals_R1.csv` (passages) and `decisions/ai_proposals_R1_출전단위.csv` (units of divided passages) give the labels of the language-model first pass for every unit (decision, codes, Rome associations, bowel habit and confidence), without its reasons, for the comparison of the first pass with the final decisions.
- `d2/` holds the sampling design (`design.json`), the rating key (`rating_key.csv`: rating id, unit, stratum, inclusion probability) and the include/exclude answers of the two raters (`ratings.csv`; 포함 include, 제외 exclude, blank no answer), with the label of one author for the units on which they disagreed.
- `SHA256SUMS_source_texts.txt` lists the SHA-256 checksums of the 23 source files used.

## Inputs not included

- The Donguibogam source text, 23 volumes of tagged plain text, can be obtained from the Korean Medicine Classics Database of the Korea Institute of Oriental Medicine (https://www.mediclassics.kr) under its terms of use. Put the files in `source_texts/`.
- The adjudication workbook and the rating files quote the source text, whose redistribution requires the permission of the Korea Institute of Oriental Medicine, and are available from the corresponding author on reasonable request.

## Running

Python 3.14 with the packages in `requirements.txt`, then

    python run_d2.py analyze
    python run_all.py

The results are written to `outputs/`.

## License

MIT (see `LICENSE`).
