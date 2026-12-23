"""
Comprehensive Security Verification Suite for LakeModel AI.

Runs against an isolated temporary SQLite database (never touches live or local production data)
and NEVER prints any session token, MCP token, or API key.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

# Configure isolated temporary database & production-like fail-closed defaults BEFORE importing app
_TMP_DIR = tempfile.TemporaryDirectory(prefix="lakemodel_sec_test_")
_DB_PATH = Path(_TMP_DIR.name) / "security_test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_DB_PATH.as_posix()}"
os.environ["APP_ENV"] = "production"
os.environ["SSO_TRUSTED_MODE"] = "off"
os.environ["ALLOW_LOCAL_DEV_AUTH"] = "false"
os.environ["DEMO_PERSONA_SWITCHER"] = "false"
os.environ["OTP_ALLOW_DEV_PREVIEW"] = "true"  # Only for reading OTP code in isolated in-process test
os.environ["SMTP_HOST"] = ""
os.environ["ADMIN_EMAILS"] = ""
os.environ["CORS_ORIGINS"] = "https://lakemodelai.kwwlab.dev,http://localhost:3000"

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402


PUBLIC_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/health"),
    ("GET", "/api/auth/me"),
    ("POST", "/api/auth/register/request-otp"),
    ("POST", "/api/auth/login/request-otp"),
    ("POST", "/api/auth/verify-otp"),
    ("POST", "/api/auth/logout"),
}


def _register_and_login(full_name: str, email: str, org: str = "Security Test Org") -> TestClient:
    c = TestClient(app)
    r1 = c.post(
        "/api/auth/register/request-otp",
        json={"full_name": full_name, "contact": email, "organization": org, "role": "Data Architect"},
    )
    assert r1.status_code == 200, f"register/request-otp failed: {r1.status_code} {r1.text}"
    d1 = r1.json()
    code = d1.get("dev_otp_preview")
    assert code and len(code) == 6, "Expected dev preview OTP in isolated test mode"

    r2 = c.post(
        "/api/auth/verify-otp",
        json={"challenge_id": d1["challenge_id"], "contact": email, "code": code},
    )
    assert r2.status_code == 200, f"verify-otp failed: {r2.status_code} {r2.text}"
    return c


def _sample_path(path: str) -> str:
    return (
        path.replace("{project_id}", "00000000-0000-0000-0000-000000000000")
        .replace("{entity_id}", "00000000-0000-0000-0000-000000000000")
        .replace("{rel_id}", "00000000-0000-0000-0000-000000000000")
        .replace("{snapshot_id}", "00000000-0000-0000-0000-000000000000")
        .replace("{client_id}", "test-client")
        .replace("{cr_id}", "00000000-0000-0000-0000-000000000000")
        .replace("{published_slug}", "enterprise-retail-event-hub-lakehouse")
        .replace("{fmt}", "dbml")
        .replace("{token}", "invalid-test-token")
    )


def run_all_security_tests() -> None:
    with TestClient(app) as anon:
        # 1. Public allowlist sanity
        assert anon.get("/api/health").status_code == 200
        me_anon = anon.get("/api/auth/me")
        assert me_anon.status_code == 200
        me_json = me_anon.json()
        assert me_json["authenticated"] is False
        assert me_json["display_name"] == ""
        assert me_json["allow_persona_switcher"] is False
        assert me_json["is_admin"] is False
        print("[PASS] 1. Public /api/health & /api/auth/me fail-closed when unauthenticated")

        # 2. Exhaustive sweep of EVERY registered /api/* route
        checked = 0
        failures: list[str] = []
        for route in app.routes:
            if not isinstance(route, APIRoute):
                continue
            if not route.path.startswith("/api"):
                continue
            for method in sorted(route.methods or set()):
                if method in ("HEAD", "OPTIONS"):
                    continue
                if (method, route.path) in PUBLIC_ROUTES:
                    continue
                url = _sample_path(route.path)
                resp = anon.request(method, url, json={} if method in ("POST", "PUT", "PATCH") else None)
                checked += 1
                if resp.status_code != 401:
                    failures.append(f"{method} {route.path} -> HTTP {resp.status_code} (expected 401)")
        assert not failures, "Unprotected API routes found:\n" + "\n".join(failures)
        print(f"[PASS] 2. Exhaustive route sweep: all {checked} protected /api/* routes returned 401 without auth")

        # 3. Spoofed SSO / identity headers rejected with 401 when SSO_TRUSTED_MODE=off
        spoof_headers = [
            {"X-Auth-User-Email": "admin@company.com"},
            {"X-Remote-User": "admin@company.com"},
            {"X-Forwarded-Email": "admin@company.com"},
            {"X-Forwarded-User": "admin@company.com"},
            {"Cf-Access-Authenticated-User-Email": "admin@company.com"},
            {"X-LakeModel-User": "Priya Nair"},
        ]
        for hdr in spoof_headers:
            r = anon.get("/api/projects", headers=hdr)
            assert r.status_code == 401, f"Spoofed header {hdr} was not rejected: {r.status_code}"
        print(f"[PASS] 3. All {len(spoof_headers)} spoofed identity headers rejected with 401 (SSO_TRUSTED_MODE=off)")

        # 4. Fail-closed check: ALLOW_LOCAL_DEV_AUTH / DEMO_PERSONA_SWITCHER ignored in production or missing APP_ENV
        for env_val in ("production", ""):
            os.environ["APP_ENV"] = env_val
            os.environ["ALLOW_LOCAL_DEV_AUTH"] = "true"
            os.environ["DEMO_PERSONA_SWITCHER"] = "true"
            assert anon.get("/api/projects").status_code == 401
            assert anon.get("/api/auth/me").json()["allow_persona_switcher"] is False
        os.environ["APP_ENV"] = "production"
        os.environ["ALLOW_LOCAL_DEV_AUTH"] = "false"
        os.environ["DEMO_PERSONA_SWITCHER"] = "false"
        print("[PASS] 4. Local-dev bypass & persona switcher strictly disabled in production and when APP_ENV is missing")

        # 5. MCP auth: missing & wrong token return 401 on EVERY method (ping, initialize, tools/list, tools/call)
        for rpc_method in ("ping", "initialize", "tools/list", "tools/call"):
            payload = {"jsonrpc": "2.0", "id": 1, "method": rpc_method, "params": {"name": "list_models", "arguments": {}}}
            assert anon.post("/api/mcp", json=payload).status_code == 401
            assert anon.post("/api/mcp", headers={"Authorization": "Bearer wrong-token"}, json=payload).status_code == 401
            assert anon.post("/api/mcp/c/wrong-token", json=payload).status_code == 401
        assert anon.get("/api/mcp").status_code == 401
        assert anon.delete("/api/mcp").status_code == 401
        assert anon.get("/api/mcp/config").status_code == 401
        print("[PASS] 5. MCP /api/mcp, /api/mcp/c/{token} & /api/mcp/config return 401 without valid auth on every method")

        # 6. Register two distinct architects (Alice & Bob)
        alice = _register_and_login("Alice Architect", "alice.sec@example.com")
        bob = _register_and_login("Bob Reviewer", "bob.sec@example.com")

        # 7. MCP valid Bearer token, ChatGPT tokenized URL, snippets & immediate token rotation
        cfg_resp = alice.get("/api/mcp/config")
        assert cfg_resp.status_code == 200
        cfg = cfg_resp.json()
        claude_hdr = cfg["snippets"]["claude_code_antigravity"]["mcpServers"]["lakemodel-ai"]["headers"]["Authorization"]
        vscode_hdr = cfg["snippets"]["vscode_copilot"]["servers"]["lakemodel-ai"]["headers"]["Authorization"]
        cursor_hdr = cfg["snippets"]["cursor"]["mcpServers"]["lakemodel-ai"]["headers"]["Authorization"]
        assert claude_hdr.startswith("Bearer ") and claude_hdr == vscode_hdr == cursor_hdr
        old_token = claude_hdr.split(" ", 1)[1]
        assert cfg["chatgpt_endpoint"].endswith(f"/api/mcp/c/{old_token}")

        # Valid token works via Authorization: Bearer AND via ChatGPT /c/{token}
        for rpc_method in ("ping", "initialize", "tools/list"):
            p = {"jsonrpc": "2.0", "id": 1, "method": rpc_method, "params": {}}
            assert anon.post("/api/mcp", headers={"Authorization": f"Bearer {old_token}"}, json=p).status_code == 200
            assert anon.post(f"/api/mcp/c/{old_token}", json=p).status_code == 200

        # Rotate token -> old token stops working IMMEDIATELY, new token works immediately
        rot_resp = alice.post("/api/mcp/rotate-token")
        assert rot_resp.status_code == 200
        rot_cfg = rot_resp.json()
        new_token = rot_cfg["snippets"]["claude_code_antigravity"]["mcpServers"]["lakemodel-ai"]["headers"]["Authorization"].split(" ", 1)[1]
        assert new_token != old_token

        p_list = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        assert anon.post("/api/mcp", headers={"Authorization": f"Bearer {old_token}"}, json=p_list).status_code == 401
        assert anon.post(f"/api/mcp/c/{old_token}", json=p_list).status_code == 401
        assert anon.post("/api/mcp", headers={"Authorization": f"Bearer {new_token}"}, json=p_list).status_code == 200
        assert anon.post(f"/api/mcp/c/{new_token}", json=p_list).status_code == 200
        print("[PASS] 6. MCP Bearer + ChatGPT URL auth verified; token rotation immediately revokes old token")

        # 8. Verified session actor, publish bypass blocked, owner self-approve blocked, peer approve succeeds
        proj_resp = alice.post(
            "/api/projects",
            json={"name": "Security Audit Model", "domain": "security", "target_platform": "snowflake", "created_by": "Fake Impersonator"},
        )
        assert proj_resp.status_code == 200
        proj = proj_resp.json()
        assert proj["created_by"] == "Alice Architect", f"Spoofed created_by was not ignored: {proj['created_by']}"
        pid = proj["id"]

        # Add a table so model can be submitted for review
        ent_resp = alice.post(
            f"/api/projects/{pid}/entities",
            json={
                "layer": "SILVER",
                "table_kind": "TABLE",
                "logical_name": "Customer",
                "physical_name": "cust",
                "columns": [
                    {"ordinal": 0, "logical_name": "Customer ID", "physical_name": "cust_id", "data_type": "NUMBER(38,0)", "nullable": False, "is_pk": True}
                ],
            },
        )
        assert ent_resp.status_code == 200

        # Publish route CANNOT set APPROVED without review
        pub_bypass = alice.patch(f"/api/projects/{pid}/publish?is_published=true&status=APPROVED")
        assert pub_bypass.status_code == 403, f"Publish bypass was allowed: {pub_bypass.status_code}"

        # Submit for review (spoofed submitted_by ignored)
        sub_resp = alice.post(f"/api/projects/{pid}/submit-review", json={"submitted_by": "Random Stranger", "comment": "Ready"})
        assert sub_resp.status_code == 200
        assert sub_resp.json()["owner"] == "Alice Architect"

        # Owner tries to self-approve with a made-up reviewer_name -> MUST BE 403!
        self_app = alice.post(
            f"/api/projects/{pid}/review",
            json={"reviewer_name": "Made Up Reviewer", "decision": "APPROVED", "comment": "LGTM"},
        )
        assert self_app.status_code == 403, f"Owner self-approval was not blocked: {self_app.status_code}"

        # Second signed-in architect (Bob) approves -> 200 APPROVED & published
        peer_app = bob.post(
            f"/api/projects/{pid}/review",
            json={"reviewer_name": "Someone Else", "decision": "APPROVED", "comment": "Peer verified"},
        )
        assert peer_app.status_code == 200
        assert peer_app.json()["status"] == "APPROVED"
        approved_reviews = [r for r in peer_app.json()["reviews"] if r["action"] == "APPROVED"]
        assert approved_reviews and approved_reviews[0]["actor_name"] == "Bob Reviewer"
        print("[PASS] 7. Spoofed actors ignored, publish bypass blocked (403), self-approve blocked (403), peer approve succeeded")

        # 9. Admin role enforcement when ADMIN_EMAILS is configured + secret masking + SSRF block
        os.environ["ADMIN_EMAILS"] = "alice.sec@example.com"
        assert alice.get("/api/auth/me").json()["is_admin"] is True
        assert bob.get("/api/auth/me").json()["is_admin"] is False

        # Non-admin Bob blocked from Settings update, token rotation, governance policy, and deleting Alice's model
        assert bob.put("/api/settings", json={"organization_name": "Hacked Org"}).status_code == 403
        assert bob.post("/api/settings/naming-standards/reset").status_code == 403
        assert bob.post("/api/settings/test-llm", json={"llm_provider": "demo"}).status_code == 403
        assert bob.put("/api/standards/governance-policy", json={"min_approvals": 2}).status_code == 403
        assert bob.post("/api/mcp/rotate-token").status_code == 403
        assert bob.delete(f"/api/projects/{pid}").status_code == 403

        # Admin Alice can save settings, and stored keys are NEVER returned
        s_resp = alice.put(
            "/api/settings",
            json={"organization_name": "Verified Org", "llm_api_key": "dummy-secret-test-val", "databricks_token": "dummy-dbx-val"},
        )
        assert s_resp.status_code == 200
        s_text = s_resp.text
        assert "dummy-secret-test-val" not in s_text
        assert "dummy-dbx-val" not in s_text
        assert "mcp_connector_token" not in s_text
        assert s_resp.json()["llm_api_key_set"] is True
        assert s_resp.json()["databricks_token_set"] is True

        # SSRF protection on test-llm against EC2 metadata IP
        ssrf = alice.post(
            "/api/settings/test-llm",
            json={"llm_provider": "custom", "llm_base_url": "http://169.254.169.254/latest/meta-data", "llm_api_key": "dummy-key"},
        )
        assert ssrf.status_code == 200 and ssrf.json()["ok"] is False
        assert "blocked" in ssrf.json()["message"].lower() or "https" in ssrf.json()["message"].lower()

        # Bob CAN still delete his OWN model even as non-admin
        bob_p = bob.post("/api/projects", json={"name": "Bob Own Model", "domain": "sales"}).json()
        assert bob.delete(f"/api/projects/{bob_p['id']}").status_code == 200

        # Reset ADMIN_EMAILS="" (public preview mode: signed-in users are admins)
        os.environ["ADMIN_EMAILS"] = ""
        assert bob.get("/api/auth/me").json()["is_admin"] is True
        print("[PASS] 8. Admin role enforcement, owner delete check, secret masking & SSRF guard verified")

        # 10. Signed-in Studio workflows: presence, imports, exports & Business Portal
        assert alice.post(
            f"/api/projects/{pid}/presence",
            json={"client_id": "c1", "user_name": "Spoofed", "role": "Architect", "source": "studio"},
        ).status_code == 200
        pres = alice.get(f"/api/projects/{pid}/presence").json()
        assert any(p["user_name"] == "Alice Architect" for p in pres["peers"])

        assert alice.get(f"/api/exports/s2t-excel/{pid}").status_code == 200
        assert alice.get(f"/api/exports/architecture-word/{pid}").status_code == 200
        assert alice.post(f"/api/imports/erwin-sample?project_id={pid}&target_layer=SILVER&schema_name=sec").status_code == 200

        slug = proj["published_slug"]
        assert anon.get(f"/api/exports/portal/{slug}").status_code == 401
        assert alice.get(f"/api/exports/portal/{slug}").status_code == 200

        # SSE stream requires sign-in (401 without session, 200 text/event-stream with session cookie)
        assert anon.get(f"/api/projects/{pid}/events").status_code == 401
        import asyncio as _asyncio

        async def _check_sse_stream():
            cookie_val = alice.cookies.get("lakemodel_session", "")
            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": f"/api/projects/{pid}/events",
                "raw_path": f"/api/projects/{pid}/events".encode(),
                "query_string": b"",
                "headers": [
                    (b"host", b"testserver"),
                    (b"cookie", f"lakemodel_session={cookie_val}".encode()),
                ],
            }
            got_start = {}
            got_chunk = bytearray()
            disconnected = _asyncio.Event()

            async def receive():
                await disconnected.wait()
                return {"type": "http.disconnect"}

            async def send(msg):
                if msg["type"] == "http.response.start":
                    got_start["status"] = msg["status"]
                    got_start["headers"] = {k.decode().lower(): v.decode() for k, v in msg.get("headers", [])}
                elif msg["type"] == "http.response.body":
                    body = msg.get("body", b"")
                    if body:
                        got_chunk.extend(body)
                        disconnected.set()

            task = _asyncio.create_task(app(scope, receive, send))
            await _asyncio.wait_for(disconnected.wait(), timeout=5.0)
            task.cancel()
            try:
                await task
            except _asyncio.CancelledError:
                pass
            return got_start, bytes(got_chunk)

        sse_start, sse_chunk = _asyncio.run(_check_sse_stream())
        assert sse_start.get("status") == 200, sse_start
        assert "text/event-stream" in sse_start.get("headers", {}).get("content-type", ""), sse_start
        assert b"event: connected" in sse_chunk, sse_chunk

        # Explicit SSO_TRUSTED_MODE gating: cloudflare_access trusts ONLY Cf-Access header, still rejects X-Auth-User-Email
        os.environ["SSO_TRUSTED_MODE"] = "cloudflare_access"
        assert anon.get("/api/projects", headers={"X-Auth-User-Email": "spoof@evil.com"}).status_code == 401
        assert anon.get("/api/projects", headers={"Cf-Access-Authenticated-User-Email": "cf.arch@company.com"}).status_code == 200
        os.environ["SSO_TRUSTED_MODE"] = "off"

        # CORS middleware never falls back to "*" with allow_credentials=True
        cors_mw = [m for m in app.user_middleware if "CORSMiddleware" in str(m.cls)]
        assert cors_mw and "*" not in cors_mw[0].kwargs.get("allow_origins", [])
        print("[PASS] 9. Signed-in presence, SSE stream, imports, exports, Business Portal, SSO mode gate & fixed-origin CORS verified")

    engine.dispose()
    _TMP_DIR.cleanup()
    print("\nALL 9 SECURITY VERIFICATION SUITES PASSED!")


if __name__ == "__main__":
    run_all_security_tests()
