#!/usr/bin/env bash
# Reproduce the replication: fb_verbatim vs fb_abstract on mini-harness@v2.
#
#   ./run_experiment.sh 7b            # qwen2.5-coder-7b-8k, 1 worker
#   ./run_experiment.sh 3b            # qwen2.5-coder-3b-8k, 2 workers
#   RUNS=3 MAX_STEPS=15 SANDBOX=container ./run_experiment.sh 7b
#
# Needs: pip install -r requirements.txt, Ollama with the 8K Modelfiles from
# mini-harness/ollama/ created, and (for SANDBOX=container) the mini-harness-sandbox image
# built from mini-harness/sandbox/Containerfile.
set -euo pipefail

SIZE="${1:?usage: $0 7b|3b}"
case "$SIZE" in
  7b) MODEL=qwen2.5-coder-7b-8k; WORKERS="${WORKERS:-1}" ;;
  3b) MODEL=qwen2.5-coder-3b-8k; WORKERS="${WORKERS:-2}" ;;
  *) echo "size must be 7b or 3b" >&2; exit 2 ;;
esac
RUNS="${RUNS:-3}"
MAX_STEPS="${MAX_STEPS:-15}"
SANDBOX="${SANDBOX:-container}"

export OPENAI_BASE_URL="${OPENAI_BASE_URL:-http://localhost:11434/v1}"
export OPENAI_API_KEY="${OPENAI_API_KEY:-ollama}"
export OPENAI_MODEL="$MODEL"

ollama list | grep -q "^$MODEL" || { echo "missing Ollama model $MODEL (ollama create it from mini-harness/ollama/)" >&2; exit 1; }
if [ "$SANDBOX" = container ]; then
  podman image exists mini-harness-sandbox:latest || { echo "missing image mini-harness-sandbox:latest" >&2; exit 1; }
fi

echo "model=$MODEL runs=$RUNS workers=$WORKERS max_steps=$MAX_STEPS sandbox=$SANDBOX"
python -m evals.run_eval --configs fb_verbatim,fb_abstract --runs "$RUNS" --workers "$WORKERS" \
  --max-steps "$MAX_STEPS" --sandbox "$SANDBOX" --out results

LATEST="$(ls -dt results/*/ | head -1)"
mkdir -p "data/$SIZE"
cp -r "$LATEST" "data/$SIZE/"
echo "copied $LATEST -> data/$SIZE/"
python analysis/make_report.py data/7b data/3b --out report
