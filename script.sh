#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONDA_ENV="${CONDA_ENV:-ic-qt-2026}"
LOG_DIR="${PROJECT_DIR}/logs"
LOG_FILE="${LOG_FILE:-${LOG_DIR}/trojan_dataset_builder_$(date +%Y%m%d_%H%M%S).log}"
PID_FILE="${PID_FILE:-${LOG_DIR}/trojan_dataset_builder.pid}"
LOG_PATH_FILE="${PID_FILE}.log"

mkdir -p "${LOG_DIR}"

if [[ "${1:-}" == "--worker" ]]; then
  shift
  cd "${PROJECT_DIR}"

  if command -v conda >/dev/null 2>&1; then
    CONDA_BASE="$(conda info --base)"
  elif [[ -f "${HOME}/miniconda3/etc/profile.d/conda.sh" ]]; then
    CONDA_BASE="${HOME}/miniconda3"
  elif [[ -f "${HOME}/anaconda3/etc/profile.d/conda.sh" ]]; then
    CONDA_BASE="${HOME}/anaconda3"
  else
    echo "Erro: Conda nao encontrado no PATH, em ~/miniconda3 ou em ~/anaconda3."
    exit 1
  fi

  # shellcheck source=/dev/null
  source "${CONDA_BASE}/etc/profile.d/conda.sh"
  conda activate "${CONDA_ENV}"

  exec python scripts/trojan_dataset_builder.py "$@"
fi

if [[ -s "${PID_FILE}" ]] && kill -0 "$(cat "${PID_FILE}")" 2>/dev/null; then
  echo "O processamento ja esta rodando com PID $(cat "${PID_FILE}")."
  if [[ -s "${LOG_PATH_FILE}" ]]; then
    echo "Log: $(cat "${LOG_PATH_FILE}")"
  fi
  exit 0
fi

DEFAULT_ARGS=(
  --input-dir data/raw/input_circuits
  --output-dir results/datasets/dataset_all_trojan
  --split-name full
  --n-infected-per-circuit 10
  --n-repetitions 15
  --shots 512
  --seed 42
)

if [[ "$#" -gt 0 ]]; then
  RUN_ARGS=("$@")
else
  RUN_ARGS=("${DEFAULT_ARGS[@]}")
fi

nohup bash "${BASH_SOURCE[0]}" --worker "${RUN_ARGS[@]}" >"${LOG_FILE}" 2>&1 &
PID="$!"
echo "${PID}" >"${PID_FILE}"
echo "${LOG_FILE}" >"${LOG_PATH_FILE}"
disown "${PID}" 2>/dev/null || true

echo "Processamento iniciado em background."
echo "PID: ${PID}"
echo "Log: ${LOG_FILE}"
echo "Para acompanhar: tail -f \"${LOG_FILE}\""
