# ASTONAT.CLOUD — Cloudflare Tunnel + Google Login Setup

`cloudflared` is already installed and running as a Windows service on this PC using a remotely-managed Cloudflare Tunnel (`C:\ProgramData\cloudflared\token`).

## 1. Run the Custom Portal Locally

```powershell
python C:\Users\MomAntiGravity\.gemini\antigravity\scratch\astonat-cloud-portal\server.py
```

The portal listens on `http://127.0.0.1:8888`.

## 2. Add Public Hostnames in Cloudflare Zero Trust

Open **Cloudflare Zero Trust Dashboard** → **Networks** → **Tunnels** → select your active tunnel → **Public Hostname** → **Add a public hostname** for each route:

| Public Hostname | Service URL | Extra Settings |
|---|---|---|
| `astonat.cloud` | `http://127.0.0.1:8888` | — |
| `leakbot.astonat.cloud` | `http://127.0.0.1:48920` | — |
| `files.astonat.cloud` | `http://127.0.0.1:8085` | — |
| `sunshine.astonat.cloud` | `https://127.0.0.1:47990` | Enable **No TLS Verify** |
| `deckvault.astonat.cloud` | `http://127.0.0.1:48720` | — |
| `media.astonat.cloud` | `http://127.0.0.1:8096` | — |
| `sync.astonat.cloud` | `http://127.0.0.1:8384` | — |
| `cams.astonat.cloud` | `http://127.0.0.1:1984` | — |
| `copilot.astonat.cloud` | `http://127.0.0.1:<PORT>` | Replace `<PORT>` with Support Copilot's local port |

## 3. Enable Google Login Gate (Cloudflare Access)

1. In **Google Cloud Console** → **APIs & Services** → **Credentials**, create an **OAuth 2.0 Client ID** (Web application) using the redirect URI shown in Cloudflare Zero Trust.
2. In **Cloudflare Zero Trust** → **Settings** → **Authentication** → **Login methods** → **Add new** → **Google**, paste your Client ID and Client Secret.
3. Under **Access** → **Applications** → **Add an application** → **Self-hosted**:
   - **Application domain**: `*.astonat.cloud` (and a second rule or domain entry for apex `astonat.cloud`).
   - **Policy**: **Allow** → **Emails** → your Google account email(s).
   - **Login method**: Select **Google**.
4. *(Optional)* Customize the Cloudflare Access login page logo under **Settings** → **Custom Pages** → **Login page** so even the Google login gate shows your Astonat branding.

## 4. Antigravity & Sunshine/Artemis Notes

- **Antigravity:** Enable **Settings → Application → Enable Remote Control** in the Antigravity App (or run `agy remote-control start`) to control your PC from `https://antigravity.google.com`.
- **Sunshine / Artemis:** `sunshine.astonat.cloud` gives you full access to Sunshine's web UI. Actual Artemis game/desktop streaming uses UDP (`47984–48010`), which Cloudflare Tunnel cannot proxy—keep Tailscale or direct UDP port forwarding for the video stream itself.
