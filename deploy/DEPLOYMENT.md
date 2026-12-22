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
   CORS_ORIGINS=https://lakemodelai.kwwlabs.dev
   PUBLIC_MCP_BASE_URL=https://api.lakemodelai.kwwlabs.dev
   DEMO_PERSONA_SWITCHER=false
   OTP_ALLOW_DEV_PREVIEW=false

   # SMTP (AWS SES / Resend / Postmark) for Email OTP
   SMTP_HOST=email-smtp.us-east-1.amazonaws.com
   SMTP_PORT=587
   SMTP_USER=...
   SMTP_PASS=...
   SMTP_FROM=LakeModel AI <noreply@kwwlabs.dev>
   SMTP_USE_TLS=true
   ```
4. Restart the backend:
   ```bash
   sudo systemctl restart lakemodel-backend
   curl -fsS https://api.lakemodelai.kwwlabs.dev/api/health
   ```
