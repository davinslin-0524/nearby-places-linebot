#!/usr/bin/env bash
set -euo pipefail

# One-command deployment script for Google Cloud Run (works in Cloud Shell or local gcloud CLI)
#
# Required environment variables (or set in .env):
#   GCP_PROJECT_ID             (defaults to current gcloud config project)
#   LINE_CHANNEL_ACCESS_TOKEN
#   LINE_CHANNEL_SECRET
#   GOOGLE_PLACES_API_KEY
#
# Optional:
#   GCP_REGION                 (default: asia-east1)
#   SERVICE_NAME               (default: nearby-places-linebot)

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

PROJECT_ID="${GCP_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${GCP_REGION:-asia-east1}"
SERVICE_NAME="${SERVICE_NAME:-nearby-places-linebot}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Error: GCP_PROJECT_ID is not set. Run: gcloud config set project <YOUR_PROJECT_ID>" >&2
  exit 1
fi

for var in LINE_CHANNEL_ACCESS_TOKEN LINE_CHANNEL_SECRET GOOGLE_PLACES_API_KEY; do
  if [[ -z "${!var:-}" ]]; then
    echo "Error: Environment variable ${var} is required (export it or put it in .env)." >&2
    exit 1
  fi
done

echo "==> Enabling required GCP APIs on project ${PROJECT_ID}..."
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  --project="${PROJECT_ID}"

echo "==> Deploying ${SERVICE_NAME} to Cloud Run (${REGION})..."
gcloud run deploy "${SERVICE_NAME}" \
  --source=. \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --platform=managed \
  --allow-unauthenticated \
  --memory=512Mi \
  --cpu=1 \
  --min-instances=0 \
  --max-instances=5 \
  --set-env-vars="LINE_CHANNEL_ACCESS_TOKEN=${LINE_CHANNEL_ACCESS_TOKEN},LINE_CHANNEL_SECRET=${LINE_CHANNEL_SECRET},GOOGLE_PLACES_API_KEY=${GOOGLE_PLACES_API_KEY},SEARCH_RADIUS_METERS=${SEARCH_RADIUS_METERS:-1500},MIN_RATING=${MIN_RATING:-4.0},MIN_REVIEW_COUNT=${MIN_REVIEW_COUNT:-30},MAX_RESULTS=${MAX_RESULTS:-10},LANGUAGE_CODE=${LANGUAGE_CODE:-zh-TW}"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --format='value(status.url)')"

echo "==> Setting PUBLIC_BASE_URL=${SERVICE_URL} to enable /api/photo proxy..."
gcloud run services update "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --update-env-vars="PUBLIC_BASE_URL=${SERVICE_URL}"

echo ""
echo "=========================================================="
echo " Deployment complete!"
echo " Service URL : ${SERVICE_URL}"
echo " Health Check: ${SERVICE_URL}/health"
echo " LINE Webhook: ${SERVICE_URL}/webhook"
echo "=========================================================="
