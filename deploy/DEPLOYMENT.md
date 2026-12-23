# Deploying LakeModel AI: Vercel (Frontend) + AWS EC2 (Backend & MCP Server)

## Architecture
- **Frontend (Vercel):** `https://lakemodelai.kwwlabs.dev` (Next.js App Router, proxies `/api/*` + unbuffered SSE to EC2)
- **Backend + 16-Tool MCP Server (AWS EC2):** `https://api.lakemodelai.kwwlabs.dev` (FastAPI + Uvicorn + Caddy automatic HTTPS)

---

## 1. DNS Records (on `kwwlabs.dev`)
| Type | Name | Target |
|---|---|---|
| `CNAME` | `lakemodelai` | `cname.vercel-dns.com` |
| `A` | `api.lakemodelai` | `<YOUR_AWS_EC2_PUBLIC_IP>` |

---

## 2. Connect Vercel to `frontend/`
1. In Vercel, import `https://github.com/kumargauraw/lakemodelai`.
2. Set **Root Directory** to `frontend`.
3. Add **Environment Variable**:
   - `BACKEND_INTERNAL_URL` = `https://api.lakemodelai.kwwlabs.dev`
4. Add Custom Domain: `lakemodelai.kwwlabs.dev`.
5. Deploy!

---

## 3. Set Up AWS EC2 Backend
1. Open ports **80** and **443** in your EC2 Security Group (keep port `8000` closed publicly).
2. SSH into your Ubuntu EC2 instance and run:
   ```bash
   git clone https://github.com/kumargauraw/lakemodelai.git /opt/lakemodelai
   sudo bash /opt/lakemodelai/deploy/aws_ec2_setup.sh api.lakemodelai.kwwlabs.dev
   ```
3. Configure `/opt/lakemodelai/backend/.env`:
   ```env
   APP_ENV=production
   CORS_ORIGINS=https://lakemodelai.kwwlab.dev
   PUBLIC_MCP_BASE_URL=https://api.lakemodelai.kwwlab.dev
   SSO_TRUSTED_MODE=off
   ALLOW_LOCAL_DEV_AUTH=false
   DEMO_PERSONA_SWITCHER=false
   OTP_ALLOW_DEV_PREVIEW=false
   # Optional: restrict Settings, MCP token rotation & deleting others' models to specific admins
   # ADMIN_EMAILS=you@yourdomain.com

   # SMTP (AWS SES / Resend / Postmark) for Email OTP
   SMTP_HOST=smtp.resend.com
   SMTP_PORT=587
   SMTP_USER=resend
   SMTP_PASS=...
   SMTP_FROM=LakeModel AI <no-reply@kwwlab.dev>
   SMTP_USE_TLS=true
   ```
4. **Reverse Proxy Security (Required if enabling SSO headers):**
   - By default `SSO_TRUSTED_MODE=off`, so all identity headers (`X-Auth-User-Email`, `X-Remote-User`, `X-Forwarded-Email`, `Cf-Access-Authenticated-User-Email`, `X-LakeModel-User`) are completely ignored.
   - If you ever enable an explicit `SSO_TRUSTED_MODE` (`cloudflare_access`, `databricks_obo`, or `proxy_header`), your reverse proxy (OpenLiteSpeed / Caddy / NGINX) **must strip** all spoofable identity headers from untrusted external requests before forwarding to Uvicorn (see `deploy/Caddyfile` for the exact header-strip list).
5. **MCP Authentication & Token Rotation:**
   - `/api/mcp` requires `Authorization: Bearer <token>` on every method (`ping`, `initialize`, `tools/list`, `tools/call`).
   - `/api/mcp/c/<token>` provides a tokenized URL for ChatGPT Desktop custom MCP connectors.
   - Sign in to Studio → **Settings (⚙) → MCP Server** to copy your authenticated snippets or click **Rotate MCP Token** to immediately revoke the old token.
6. Restart the backend:
   ```bash
   sudo systemctl restart lakemodel-backend
   curl -fsS https://api.lakemodelai.kwwlab.dev/api/health
   ```
