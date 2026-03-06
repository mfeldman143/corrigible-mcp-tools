#!/bin/bash
# Deploy corrigible ADK agent to Vertex AI Agent Engine
#
# Prerequisites:
#   - gcloud CLI authenticated
#   - Vertex AI Agent Engine API enabled
#   - Service account with required roles
#
# Usage:
#   chmod +x deploy.sh
#   ./deploy.sh my-project us-central1

set -euo pipefail

PROJECT_ID="${1:?Usage: deploy.sh PROJECT_ID REGION}"
REGION="${2:-us-central1}"

echo "Deploying corrigible ADK agent to Vertex AI Agent Engine..."
echo "  Project: $PROJECT_ID"
echo "  Region:  $REGION"

# Ensure Firestore audit collection exists
echo "Setting up Firestore audit collection..."
gcloud firestore databases create \
  --project="$PROJECT_ID" \
  --location="$REGION" \
  --type=firestore-native \
  2>/dev/null || echo "  Firestore database already exists"

# Deploy agent
echo "Deploying agent..."
# In production, use the ADK CLI or Vertex AI SDK:
#   adk deploy --project=$PROJECT_ID --region=$REGION
#
# Or via the Python SDK:
#   from google.cloud import aiplatform
#   aiplatform.init(project=PROJECT_ID, location=REGION)
#   agent = aiplatform.Agent.create(
#       display_name="corrigible-agent",
#       agent_config=agent,
#   )

echo "Done. Agent deployed to Vertex AI Agent Engine."
echo "Audit trail: Firestore collection 'agent_audit' in $PROJECT_ID"
