# MAD AI Android app

A small app around the MAD AI screens (`static/`). The screens and the thinking stay on the server, so
most changes need **no new app**: only changes in this folder do. The app adds what a browser cannot do well:

| File (`app/src/main/`) | What it does |
|---|---|
| `java/.../Voice.java` | 🎤 speech to text by the phone (Google's service first, because it knows Bangla) |
| `java/.../Speaker.java` | 🔊 read aloud |
| `java/.../MainActivity.java` | the window: server address, camera and gallery, downloads, back button |
| `java/.../PageActivity.java` | the case report, with print / "Save as PDF" |
| `java/.../AppBridge.java` | what the pages may ask of the app (`window.MadAiApp`, used by `static/android.js`) |
| `assets/start.html` | address box, "no connection" page, emergency steps without internet |

Only pages of the MAD AI address open inside the app; every other link opens in the phone's browser.
Google / Microsoft / Facebook login is not in the app yet (it must go through the phone's browser; planned, `docs/BUILD_PLAN.md`).

## Build it
From the `mad-ai` folder: `python3 scripts/build_apk.py` → `../mad-ai.apk` (for a client: `build_apk.py ask` or an address → `../mad-ai-client_<version>.apk`). The signing key is made at the first
run in `data/android/`: **keep a copy**; without it phones refuse updates.

Links in emails open the app when Android could check `https://<address>/.well-known/assetlinks.json` at install:
start MAD AI first, then install. The build writes that file (`static/assetlinks.json`: the key's public fingerprint).
Check on a phone: Settings → Apps → MAD AI → Open by default.

## Tools needed (once, about 1 GB, no admin rights)
In `~/Android`: `jdk` (Java 17, adoptium.net) and `sdk` (developer.android.com/studio → "Command line tools only",
unpacked to `sdk/cmdline-tools/latest`). Then:

    export JAVA_HOME=~/Android/jdk
    ~/Android/sdk/cmdline-tools/latest/bin/sdkmanager "platform-tools" "platforms;android-36" "build-tools;36.0.0"

## Test build
`./gradlew assembleDebug` makes an app that may also use an http address on this computer
(`adb reverse tcp:8000 tcp:8000`, then the address `http://localhost:8000`).
