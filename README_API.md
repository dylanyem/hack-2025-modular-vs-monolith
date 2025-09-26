
# Light Code Path — Run with Claude API

## 1) Install deps
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

## 2) Add your key
Create a .env file (copy .env.example) and export it:
export $(grep -v '^#' .env | xargs)

## 3) Dry run (first 2 prompts only)
python run_experiment.py --limit 2

This creates eval_filled.csv — open it, review outputs, then mark Y/N columns by hand.
When you're happy, run the full set (no --limit).

## 4) Full run
python run_experiment.py

It fills eval_filled.csv with outputs, tokens, latency. Copy those into eval_template_60.csv or just rename the file.

## 5) Score
python score.py

## Notes
• We intentionally leave Y/N columns for human judgment. Keep the rubric tight (see README_RUN.md).
• Everything uses ONE model across steps to isolate structure effects.
• If rate-limited, rerun with --limit to batch in chunks.
