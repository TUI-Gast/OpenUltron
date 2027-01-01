# Deploy Gast's account and MCP bridge on Render

The Gast bridge is a separate, inference-independent ASGI service at
`ultron.server.gast_service:app`. It provides Gast account linking, OAuth,
and MCP endpoints without initializing an AI engine. Chat inference can be
configured separately and is not required for this service to start.

## Create the service

1. Create a Render Blueprint from this repository and select the
   `feat/gast-universal-device-control` branch.
2. Supply `GAST_BRIDGE_DATABASE_URL`, `SUPABASE_URL`, and
   `SUPABASE_ANON_KEY` as Render environment values.
3. Deploy and wait for `/health` to return an OK status.
4. Check `/ready` to verify the database connection and required auth
   configuration. The endpoint returns only configuration names/status,
   never secret values.

The Docker image retains `ultron` as its entrypoint; the Blueprint invokes
`gast-bridge`, which starts Uvicorn directly. No Gemini, OpenAI, or other
inference key is required by this bridge service.

## Storage

The bridge stores durable account/connector state in the external PostgreSQL
database configured by `GAST_BRIDGE_DATABASE_URL`. Do not use the container's
local filesystem for durable user data. Keep database credentials and Supabase
keys in Render's environment settings; never commit them to the repository.

Render free instances may spin down after inactivity. The external database
remains the durable store independently of the web service lifecycle.
