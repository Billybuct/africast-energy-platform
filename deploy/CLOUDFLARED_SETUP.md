# Optional Cloudflare Tunnel setup

The local web application does not require `cloudflared`.

The program is needed only for the optional temporary public-access path started by `Start-SharedAccess.ps1`.

## Download

Download the Windows `cloudflared.exe` client from the official Cloudflare Tunnel download page:

```text
https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/
```

## File location

Place the executable at:

```text
tools/cloudflared.exe
```

The launcher resolves the file relative to the deployed project root.

## Pre-start checks

1. Start the local application on `127.0.0.1:8000`.
2. Confirm `/api/health` returns HTTP 200 and `energy_available: true`.
3. Confirm the authentication gateway port `8010` is free.
4. Download `cloudflared.exe` from the official source and place it in `tools/`.
5. Run:

```powershell
cd .\Script\africast-energy-platform
.\deploy\Start-SharedAccess.ps1
```

6. Check that the script prints both the team and visitor access information.
7. Test the public HTTPS link from another device.
8. Keep the application, gateway and tunnel processes running for the duration of the demonstration.

The temporary URL stops working when the local process or tunnel stops.

Do not distribute a `cloudflared.exe` binary copied from an untrusted source. The binary is intentionally excluded from the source delivery.

## 2026-11-25 delivery update

The launcher uses `africast-energy-platform/.venv/Scripts/python.exe` explicitly. It checks that ports and client are ready, then waits for the gateway login page before starting the tunnel. Run `setup.cmd` in the project root first.
