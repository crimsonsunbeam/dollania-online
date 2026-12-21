# VK Bridge

A separate Render web service for publishing text posts to the authenticated user's personal VK wall.

## Endpoints

- `GET /health` — health check.
- `POST /vk/post` — publish a text post.

The posting endpoint requires:
- Render environment variable `BRIDGE_SECRET` (a long random secret chosen by the owner).
- Render environment variable `VK_ACCESS_TOKEN` (a VK API token; never commit it to Git).
- Header `Authorization: Bearer <BRIDGE_SECRET>`.
- JSON body: `{"message":"Post text"}`.

The service deliberately does not accept a VK token from request bodies and does not expose a public posting endpoint without authentication.

## Render

Runtime: Node
Root directory: `vk-bridge`
Build command: leave empty
Start command: `npm start`
Health check path: `/health`

Before posting, set `BRIDGE_SECRET` and `VK_ACCESS_TOKEN` in Render Environment.
