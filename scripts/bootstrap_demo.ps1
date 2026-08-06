param([switch]$LocalAI)
$ErrorActionPreference = "Stop"
if (-not (Test-Path .env)) {
  if ($LocalAI) { python scripts/setup_env.py --ollama } else { python scripts/setup_env.py }
}
if ($LocalAI) { docker compose --profile local-ai up --build -d } else { docker compose up --build -d }
docker compose exec api python -m scripts.seed --tenant demo --email admin@example.com --password ChangeMe123!
python scripts/run_demo.py
Write-Host "Open http://localhost:8000/docs and demo/results.json"
