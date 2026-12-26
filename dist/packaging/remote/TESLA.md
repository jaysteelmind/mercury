# Mercury Remote in a parked Tesla

This optional dashboard runs in a browser. It is off by default. No Apple app rebuild, Tesla developer account or change to the existing Mercury relay is needed. **Use it only while parked.** It cannot detect the gear position. Browser compatibility, Wi-Fi routing and the login prompt still need testing in a car.

## What is shared

A trusted computer on the car’s private Wi-Fi uses its own Tailscale access to read existing Mercury sessions. A separate HTTPS server serves a small static directory to the car. The browser never connects to the terminal relay. Swiping or tapping the arrows changes only the dashboard’s selection. Use Mercury Remote on a trusted device for any intervention.

- Everyone with dashboard access can see **all active sessions on the configured hosts**, including project names, short hostnames, agent names, lead, status, cutoff percentages, question indicators and alert severity. Only configure hosts whose sessions the viewer may see.
- The publisher reads full relay snapshots in memory. The default files exclude terminal output, user prompts, reply bodies, peer messages, alert text, session identifiers and project paths. Question detection follows Conversation mode and can flag rhetorical questions.
- For a private display, add `--include-replies` to publish up to 420 characters of the latest reply per agent. Replies can contain sensitive material. Leave this off on shared displays.
- The dashboard has no command, file, approval, microphone or freeze controls. A running process can be idle. A frozen or locked agent requires attention on a trusted device.

## Set up a private display

Use a trusted Linux computer or Mac with Python 3.10+, Tailscale, and a current patched Caddy 2 release supporting [basic_auth](https://caddyserver.com/docs/caddyfile/directives/basic_auth). The example uses a private LAN IP, a DNS name resolving to that address on the car’s network, and a matching certificate chain trusted by the browser. Your network administrator can provision these. An iPhone hotspot alone does not grant the car access to the tailnet. Do not expose the Mercury relay or the dashboard to the public internet.

1. In `dist/packaging/remote`, start the publisher as a regular user. Choose a new site directory. Replace the example with the actual Tailscale HTTPS origin for your relay. Repeat `--relay` for more hosts.

   ```sh
   install -d -m 700 "$HOME/.mercury-display"
   python3 -B tesla_dashboard.py --site "$HOME/.mercury-display/site" \
     --relay https://host.example.ts.net:8444
   ```

2. In a second terminal in the same directory, as the same user, configure the [example Caddyfile](tesla/Caddyfile). Replace the example values. Keep the private key and certificate outside the site. Use a dedicated password with Caddy’s interactive prompt. Do not reuse a Mercury or Tailscale credential.

   ```sh
   export DASH_HOST=display.example.org
   export DASH_LAN_IP=192.168.1.20
   export DASH_CERT="$HOME/.mercury-display/fullchain.pem"
   export DASH_KEY="$HOME/.mercury-display/privkey.pem"
   export DASH_SITE="$HOME/.mercury-display/site"
   DASH_HASH=$(caddy hash-password) && export DASH_HASH
   caddy validate --config tesla/Caddyfile && caddy run --config tesla/Caddyfile
   ```

3. Allow the car to reach TCP 8443 only on the trusted network. Choose a free port in the Caddyfile if necessary. Test from a private desktop browser window first. Open `https://display.example.org:8443/` using your DNS name. Expect an authentication challenge before any data appears. Sign in as `viewer`. Stop if the browser reports a certificate error or shows data without authentication in a fresh browser.
4. While parked, join that Wi-Fi network in the Tesla and open the same address. Check session switching and refresh. If the browser cannot reach the host or present the login prompt, keep using Mercury Remote on the phone. Keep authentication and TLS enabled.
5. Press Control-C in Caddy and then in the publisher when finished. The publisher removes its files on normal interruption. After a crash, stop Caddy and check for leftover files before choosing a new site directory. Browsers may remember credentials, so clear site data on a shared vehicle and rotate the dashboard password before reuse.

The publisher waits 15 seconds between polling rounds. The browser checks the published file every 10 seconds. Refresh reads that file immediately. A failed read clears the cards, and timestamps more than a minute away from the display clock are rejected. Check both clocks, network connectivity and the publisher terminal if the page shows stale or partial data.
