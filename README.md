# CHAOS X Multiplayer

The standalone `CHAOS-X.html` organizes games by zone and opens each selected game in a full-screen play view; use **HOME** to return to the platform. It works offline for solo and local two-player games. Its WebGL Neon Circuit adds a 3D night race and a saved garage with four cars whose speed, handling, nitro, and engine tone differ. Procedural Web Audio, graphics quality, screen shake, and impact particles remain configurable without external assets. This WebSocket server adds private rooms, six-character room codes, quick match, synchronized opponents, room chat, a multiplayer leaderboard, and the daily CHAOS CUP.

In an online room, **COPY INVITE LINK** copies a `?room=CODE#multiplayer` link and **WHATSAPP SHARE** sends the same challenge through WhatsApp; opening an invite link prefills the code and joins that room automatically. After an online race, both players tap **REMATCH** (on the results screen or in the lobby) to restart the race in the same room without re-entering a code.

Sound is fully synthesized with Web Audio (no audio files): named effects for clicks, race starts, nitro, near misses, crashes, shooting, tricks, wins and chat, plus an original synthwave music loop that stays calm in menus, drives during games and adds an extra arp layer while boosting — all under the existing volume/sound settings. Neon Circuit 3D adds distance fog, additive glow (stars, moon, lit windows, underglow, headlight pools, nitro flames, wet-road light streaks), drift smoke, speed streaks, rain sparks and explosion bursts, with animated car body roll/pitch, spinning/steering wheels, suspension bounce and a spring camera with boost FOV kick. The 2D games get procedural animation too: limb swing and bob, recoil and muzzle flash, zombie shamble, tank treads and turret lag, bike lean and landing squash, and car tilt with nitro flames and drift smoke. Particles and graphics-quality settings still control the effect counts for weaker devices.

## Mobile website and installable PWA

The page includes responsive touch controls, a web app manifest, launcher icons, and an offline service worker. Open the site in Android Chrome over HTTPS (or `localhost` while developing), then choose **Install app** when offered or **⋮ > Add to Home screen**. Opening the HTML directly as `file://` still supports offline games, but browser installation and service workers require a secure origin.

On phones, starting a game goes immersive: fullscreen + landscape lock where the browser allows it (with a rotate hint in portrait), big semi-transparent thumb controls overlaid on the canvas corners, swipe steering (swipe up = nitro, swipe down = brake, tap a side to change lane), optional tilt steering, and haptic vibration (toggle in settings). An FPS monitor automatically steps render resolution and particle counts down/up to keep play smooth, a wake lock keeps the screen on during a run, and near-miss combos (x2/x3/x4 within 4 seconds) plus TOP SPEED popups reward risky driving. When Chrome offers installation, a **📱 INSTALL CHAOS X APP** button appears in the header.

## Android app (Java)

Open [`android-app`](android-app/README.md) in Android Studio for the Java WebView app, or build the debug APK with its Gradle wrapper. When building from this project folder, Gradle automatically syncs the current website and PWA assets into the app before compiling. The app packages the game for offline play, switches to landscape during games, and handles Back by returning to HOME.

## Run locally

Requirements: Python 3.9 or newer.

In PowerShell:

```powershell
cd C:\Users\Balasubramanya\Downloads\chaos-x-multiplayer
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py
```

To test on a phone connected to the same Wi-Fi or hotspot, find this computer's Wi-Fi IPv4 address with `ipconfig`, allow its origin when starting the server, then open that address on the phone:

```powershell
$ip = "COMPUTER-WIFI-IP"
$env:CHAOS_X_ALLOWED_ORIGINS = "http://localhost:8765,http://127.0.0.1:8765,http://$($ip):8765,https://appassets.androidplatform.net"
.\.venv\Scripts\python.exe .\server.py
```

On the phone, open **http://COMPUTER-WIFI-IP:8765/**, replacing the placeholder with that IPv4 address. If the PC's network profile is **Public** and Windows Firewall blocks the phone, open PowerShell as Administrator and add a rule limited to the Wi-Fi interface and local subnet:

```powershell
$pythonPath = (Resolve-Path .\.venv\Scripts\python.exe).Path
New-NetFirewallRule -DisplayName "CHAOS X local phone test (TCP 8765)" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -RemoteAddress LocalSubnet -InterfaceAlias "Wi-Fi" -Profile Public -Program $pythonPath
```

Remove that temporary rule afterward with `Remove-NetFirewallRule -DisplayName "CHAOS X local phone test (TCP 8765)"` in an Administrator PowerShell. This HTTP address is for local testing; PWA installation requires HTTPS. Both players can also use the same browser on one computer via **Local Duo**; that mode needs no server.

The server serves the `CHAOS-X.html` beside `server.py`, falling back to the parent directory for local development.

## Deploy to Render

This folder includes a Render Blueprint in `render.yaml`. Create a Render Web Service from this repository and deploy the blueprint. It installs `requirements.txt`, runs `server.py`, and uses `/health` for health checks. Render supplies `PORT`; the server defaults to `8765` for local development and binds to `0.0.0.0`.

Render's `RENDER_EXTERNAL_URL` is added to the WebSocket origin allowlist automatically. If you use a custom website origin, add it to the comma-separated `CHAOS_X_ALLOWED_ORIGINS` environment variable in Render. The Android app's WebView origin (`https://appassets.androidplatform.net`) is also allowed by default. The browser connects to `/ws` using WSS automatically when the game is served over HTTPS; no permissive CORS header is needed because the page and API use the same origin. Keep the `/ws` path available through any proxy.

For local development, run `.\.venv\Scripts\python.exe .\server.py` and open **http://localhost:8765/**. For the standalone Android website, use the server address `wss://YOUR-RENDER-SERVICE.onrender.com/ws` if the game page is hosted elsewhere.

The page's setup-guide route and the PWA shell assets are served by `server.py`; game graphics and sounds are generated in the page and do not require external asset hosts.

Rooms, leaderboards, and daily cup scores are held in memory; they reset when the server restarts, and the cup also rolls over at UTC midnight. Enter the cup in the multiplayer panel, then complete online races to submit scores; each entrant is ranked by their best score that day. This prototype has no accounts, database, moderation, or anti-cheat; don't treat its scores as trusted or expose it as a production service without adding those protections.

## Realistic gameplay upgrades

Internal gameplay only — homepage, layout, branding, cards and buttons are unchanged, and all models/effects are procedural (no external assets):

- **Neon Circuit 3D:** detailed cars (spoiler, mirrors, grille, exhausts, per-garage-car styling), truck/van/sports traffic with lane changes, indicators and tailgate braking, gear-based acceleration/braking physics, drift/grip, edge scrape, visual damage with hood smoke and wobbly handling, dynamic weather (rain with spray and reduced grip, fog, lightning and thunder), gear-shift engine audio, exhaust crackle and wind rush. Online racing keeps legacy instant speeds for fairness.
- **Commando War / Tank Battle:** detailed soldiers/tanks, magazine + reload (R), spread bloom, tracers, shell casings, sandbag/crate cover that blocks bullets and movement, enemy burst fire, strafing/flanking/retreat AI, battlefield smoke, scorch decals and pickups.
- **Zombie Survival:** normal/runner/brute/spitter zombie types, flocking, zigzag runners, charging brutes with lunge attacks, acid-spitting ranged zombies, escalating waves with breathers, health/ammo drops, Shift shove, ruined-city backdrop with flickering streetlight and fog vignette, hit-stop on kills.
- **Bike Stunt X:** angular-momentum flips (tuck to spin faster), clean/sketchy/crash landing quality with flip multipliers, suspension spring compression, wheelie balance scoring, crash tumble, detailed bike/rider with exhaust flame.
- **Last Fighter (new):** the former "COMING SOON" card is unlocked as a 1v1 CPU rooftop duel (only that card changed; the rest of the homepage is untouched). Original procedural fighters, punch/kick/crouch-punch/air-kick, punch→punch→kick combo chains with damage scaling, blocking with chip damage, dodge dash with i-frames and afterimages, meter-powered dash-strike special, knockdowns/get-ups, juggles, hit-stop, health bars with damage-ghost drain, 99s timer, and a CPU opponent (KAIRO) with spacing, reaction blocking, whiff punishes, anti-spam reads and low-HP aggression ramp. Controls: A/D move, W jump, S crouch-block, J punch, K kick, SPACE special, SHIFT dodge; touch buttons + swipe toward rival = kick/special, swipe away = dodge, tap = punch.

## Mobile smoothness pass

Frame-rate-independent exponential damping for steering/speed/camera/AI smoothing (identical feel at 30/60/120Hz), physics substeps at low frame rates, multi-touch-safe held-button tracking (steer + nitro together), earlier swipe steering (24px), and long-press callout suppression. Phones default to the balanced graphics preset unless a quality was manually chosen; auto-performance now steps down faster (sustained <50fps for ~1.2s) through render scales 1/.75/.6/.5 with a ~1.6MP canvas backing budget and 1.5 DPR cap on touch. WebGL scene buffers/arrays are reused (no per-frame Float32Array or box-corner allocations), MSAA is off on touch, the 3D shader pre-warms on idle, HUD DOM nodes are reused and updated at ~12Hz only when values change, engine-audio parameters update at ~30Hz, canvas shadow blur is halved on touch and dropped when auto-perf steps down, and gradients are cached.

## Phone control options

Settings → touch controls (all saved on-device, old settings still load):

- **Racing steer modes:** 🎮 Buttons (default), 👆 Swipe, 🖐 Drag (finger-follow lane), 🎡 Wheel (on-screen steering wheel, springs back), 📱 Tilt (calibrates to your holding angle; invert option), 👉 Tap sides (hold screen half). Tap the in-game steer chip (top-left) to switch mid-race. Steer sensitivity 50–150% (capped at 100% effective online for fairness), left-hand mode swaps touch sides.
- **Arena (Tank/Commando/Zombie):** Buttons or floating 🕹 Joystick move (drag other side to aim), aim assist (default on, touch only), auto-fire when an enemy is in your aim cone while touching aim, aim sensitivity 50–150%.
- **Last Fighter:** optional 👊 punch / 🦶 kick / ⚡ special / 🛡 block buttons (default on for touch); swipe/tap controls still work.
- **Bike:** 🤸 trick button for a backflip impulse; drag/wheel/tilt lean and swipe tricks work too.
- **Global:** touch button size 80–130% and opacity 40–100%.
