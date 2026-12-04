# Public sign-up release

Start with Google sign-in. A successful first sign-in creates one private workspace as the signed-in account. The same credentials return to saved work. The app uses a one-time browser-bound PKCE flow, exact HTTPS redirects, a five-minute exchange window, a bounded in-memory login queue, and the existing HttpOnly session and CSRF controls. Browser sessions still expire after 15 minutes and require a fresh sign-in after service replacement. The SQL workspace record persists.

## One-time Google setup

1. In [Google Auth Platform](https://console.cloud.google.com/auth/overview), configure the app branding as Research Paper Navigator and choose an **External** audience. Use the existing staging homepage and its privacy section for the initial test. Request only `openid`, `email`, and `profile`. Follow Google's ownership or branding verification prompts if they apply. Choose **In production** so a Google account outside the tester list can register.
2. Create a **Web application** OAuth client. Set its **Authorized JavaScript origin** to `https://rpn-cloud-staging-34730be.onrender.com` and the **Authorized redirect URI** to `https://zuidhymdxnsagupkkmkh.supabase.co/auth/v1/callback`. The Google return URI goes to Supabase first. [Google configuration](https://developers.google.com/workspace/guides/configure-oauth-consent) · [Supabase Google setup](https://supabase.com/docs/guides/auth/social-sign-in/auth-google)
3. In the existing Supabase project under **Authentication → Sign In / Providers → Google**, add the client ID and secret directly. Under **Authentication → URL Configuration**, add the exact app callback `https://rpn-cloud-staging-34730be.onrender.com/auth/callback`. Keep email confirmation enabled, anonymous sign-ins disabled and the existing Site URL unchanged during staging.
4. Under **Authentication → Hooks**, configure **Before User Created** to use `public.rpn_gate_public_signup` after the reviewed SQL is installed. This permits Google self-registration and rejects other public signups, including direct password signup calls. It also caps new accounts at 24 per UTC day, with no email or IP addresses stored in the quota table. Existing sign-ins are separate from account creation. Tell the operator once configuration is saved. Keep the client secret out of chat and Render. [Supabase Auth Hooks](https://supabase.com/docs/guides/auth/auth-hooks)
5. The operator checks the provider configuration, allowlists the two exact callbacks and enables `RPN_CLOUD_OAUTH_PROVIDERS=google` on staging. Verify sign-up with a Google account that has never signed in, workspace recovery after sign-out and isolation from a second account before enabling Google in the production app. The callback allowlist alone cannot enable an application sign-in route.

## Email and GitHub

Supabase Free includes 50,000 monthly active users. The default Auth mail service sends only to project team addresses and has a two-email-per-hour limit. Email self-registration and password reset require a qualified sender, confirmed email delivery to independent addresses, abuse checks and tested recovery. Resend Free has a 100-email daily cap and requires a verified domain you control. Brevo Free lists 300 emails a day, with separate transactional-email activation and sender setup. No verified sender has been configured. Keep existing email sign-in available and use Google for new registrations. [Supabase plan](https://supabase.com/pricing) · [Supabase SMTP](https://supabase.com/docs/guides/auth/auth-smtp) · [Resend limits](https://resend.com/pricing) · [Resend domains](https://resend.com/docs/dashboard/domains/introduction) · [Brevo Free](https://help.brevo.com/hc/en-us/articles/208580669-FAQs-What-are-the-limits-of-the-Free-plan)

GitHub is an optional second partner. The adapter supports GitHub PKCE, while the Google-first signup hook intentionally refuses account creation from other providers. Review that policy and validate GitHub with a new account before advertising it. Register an OAuth app with the same Supabase callback and add its credentials to the corresponding Supabase provider. This does not require a repository or Render repository access. [Supabase GitHub setup](https://supabase.com/docs/guides/auth/social-sign-in/auth-github)

## Public entry and remaining gates

Production has same-origin `/create-account` and `/sign-in` pages. Its guest routes are removed. Authored sample papers remain in the internal fixture harness. Real account validation takes place separately at the [staging sign-in page](https://rpn-cloud-staging-34730be.onrender.com/workspace).

Public account deletion, email recovery, durable browser sessions across server restarts, production private-PDF credential scope, arbitrary PDF uploads and live Gemini acceptance remain outstanding. The application retains current storage quotas and keeps Gemini disabled on staging. Confirm each release control against the real hosted deployment before describing it as enabled.

## Cutover for the existing service

Use the existing Supabase project and Google web client. Google returns to the Supabase callback listed above. Add each application callback as an exact URL in Supabase when that environment is ready.

| Environment | Application callback |
| --- | --- |
| Staging | `https://rpn-cloud-staging-34730be.onrender.com/auth/callback` |
| Production | `https://research-paper-navigator-jj1u.onrender.com/auth/callback` |

Confirm Google has an External audience in Production. Check the reviewed `public.rpn_gate_public_signup` hook is active before enabling new signups. Keep anonymous signup disabled and email confirmation enabled. Set the existing staging service's `RPN_CLOUD_OAUTH_PROVIDERS=google` only after these checks. [Supabase redirect settings](https://supabase.com/docs/guides/auth/redirect-urls) · [Auth hooks](https://supabase.com/docs/guides/auth/auth-hooks)

Run `python3 -m evaluation.cloud_signup_readiness --management` for redacted status. The existing DB-scoped Management token returned 403 for Auth configuration. Supabase lists `auth_config_read` for readback and `auth_config_write` plus `project_admin_write` for configuration changes. An authorized dashboard session is an alternative. [Get Auth configuration](https://supabase.com/docs/reference/api/v1-get-auth-service-config) · [Update Auth configuration](https://supabase.com/docs/reference/api/v1-update-auth-service-config)

On staging, use an external Google account that has never signed into the app and is outside the tester list. Confirm one personal workspace is created and persists after logout and sign-in. Use a second authorized account to verify read and write denial against the first workspace's ID. Exercise daily-cap exhaustion only in isolated fixtures. Before promotion, preserve the existing rollback image at `sha256:8be297ad4656121bc694a982964bcb22d7587feb8acfac300f771e89bc5af480`. Keep arbitrary uploads and external inference outside the core release until their separate gates pass.

### Restore scoped terminal access

Use `python3 -m evaluation.cloud_signup_readiness --save-auth-token` to hand off a separate, expiring Supabase token limited to project `zuidhymdxnsagupkkmkh`. Enter it only at the hidden local prompt. It is stored alongside the database-only credential as `auth-management-token` with mode 0600. The database-only token is preserved. `python3 -m evaluation.cloud_signup_readiness --management` prefers the separate Auth token and prints only redacted booleans and HTTP status. The exact missing readback permission is `auth_config_read`. If the agent should also make the hook and callback updates, add `auth_config_write` and `project_admin_write`, which the Auth PATCH endpoint requires together. If changing settings directly in the dashboard, only the read permission is needed for CLI verification.

Render CLI access can be tested with `render services -o json`. If that returns an authentication failure, run `render login` and select the existing workspace. A successful private manifest lookup with Docker does not require adding package scopes to the separate GitHub CLI login. If Docker publishing is denied, authenticate Docker with a short-lived GitHub classic token scoped to `write:packages` only. The Render registry pull credential stays separate.

The hidden Auth-token prompt verifies the token against the exact project before saving. It can replace a previously rejected token without touching the database credential. An HTTP 401 means the endpoint did not authenticate that token. The read-only preflight should return HTTP 200 before attempting any Auth update. When the dedicated Auth token works, `python3 -m evaluation.cloud_signup_readiness --enable-staging-signup` verifies the existing hook grants and protected quota ledger, then enables the reviewed hook and appends only the staging callback. It checks the resulting settings before reporting success. It does not operate on Render or add the production callback.

### Hosted status

The reviewed hook is active and both callback entries are present. `python3 -m evaluation.cloud_signup_readiness --allow-production-callback` added the production entry after verifying the hook and staging configuration. The staging Google button is live. Chromium followed it to Google's sign-in entry at 1440, 768 and 390 px. First-time Google consent, workspace creation, logout and recovery using an external account remain pending. The latest aggregate query returned zero Google identities. The production account pages display sign-in availability without redirecting users elsewhere.

Build the authenticated candidate locally with `bash scripts/build_render_public.sh --accounts`. The candidate requires `RPN_CLOUD_WEB_ORIGIN`, `RPN_CLOUD_SUPABASE_URL` and `RPN_CLOUD_SUPABASE_PUBLISHABLE_KEY`. For the existing production service, set the origin to `https://research-paper-navigator-jj1u.onrender.com`. Set `RPN_CLOUD_DISCOVERY_ENABLED=1` to offer account-scoped discovery. The workspace-only candidate uses the installed `rpn_current_workspace_session_active()` function over the signed user's session. It takes no admin key. Private PDF, external AI and remaining hosted research workflows have separate release gates.
