# OmniControl — Complete Setup Guide

## Project Structure
```
omnicontrol/
├── agent.py                    ← PC background service
├── omnicontrol_dashboard.html  ← PC dashboard UI (PyWebView)
├── serviceAccountKey.json      ← Firebase credentials (you create this)
├── requirements.txt
└── android/
    ├── MainActivity.kt         ← Android controller logic
    └── activity_main.xml       ← Android UI layout
```

---

## Step 1 — Firebase Setup (5 minutes)

1. Go to https://console.firebase.google.com → **Create Project**
2. Enable **Realtime Database** (Start in test mode for now)
3. Enable **Storage** (default rules are fine to start)
4. Go to **Project Settings → Service Accounts → Generate new private key**
   - Save as `serviceAccountKey.json` in the same folder as `agent.py`
5. Copy your **Database URL** (looks like `https://YOUR-PROJECT-rtdb.firebaseio.com`)
6. Copy your **Storage Bucket** (looks like `YOUR-PROJECT.appspot.com`)
7. Open `agent.py` and update these two lines:
   ```python
   FIREBASE_DB_URL  = "https://YOUR-PROJECT-rtdb.firebaseio.com"
   STORAGE_BUCKET   = "YOUR-PROJECT.appspot.com"
   ```

---

## Step 2 — PC Agent Setup

### Install Python dependencies
```bash
pip install firebase-admin pyautogui mss opencv-python psutil pywebview Pillow
```

### Run the agent
```bash
python agent.py
```
The dashboard window will open. You should see the pulse dot turn green.

### Build as .exe (optional, for distribution)
```bash
pip install pyinstaller
pyinstaller --onefile --windowed --add-data "omnicontrol_dashboard.html;." agent.py
```
The `.exe` will be in the `dist/` folder.

---

## Step 3 — Android App Setup

1. Create a new Android project in Android Studio (Empty Activity, Kotlin)
2. Add Firebase to your Android project:
   - In Android Studio: **Tools → Firebase → Realtime Database → Connect**
   - OR manually: add `google-services.json` to `app/` folder
3. Replace `app/src/main/java/.../MainActivity.kt` with the provided file
4. Replace `app/src/main/res/layout/activity_main.xml` with the provided file
5. Add to `app/build.gradle` dependencies:
   ```gradle
   implementation 'com.google.firebase:firebase-database-ktx:20.3.0'
   implementation 'com.google.firebase:firebase-auth-ktx:22.3.0'
   implementation 'com.github.bumptech.glide:glide:4.16.0'
   annotationProcessor 'com.github.bumptech.glide:compiler:4.16.0'
   implementation 'com.google.android.material:material:1.11.0'
   implementation 'androidx.constraintlayout:constraintlayout:2.2.0'
   ```
6. Add drawables (create these in `res/drawable/`):
   - `dot_green.xml` — green circle shape
   - `dot_red.xml` — red circle shape
   - `trackpad_bg.xml` — dark rounded rectangle
   - `input_bg.xml` — dark rounded rectangle for text input
7. Build & Run on your Android device

---

## Firebase Database Rules (Security)
Replace the default rules with these once you add Firebase Auth:
```json
{
  "rules": {
    "users": {
      "$uid": {
        ".read": "$uid === auth.uid",
        ".write": "$uid === auth.uid"
      }
    }
  }
}
```

---

## Tuning Tips

| Setting | File | Default | Notes |
|---|---|---|---|
| Stream interval | `agent.py` | 300ms | Lower = smoother but more bandwidth |
| JPEG quality | `agent.py` | 40% | 20–60% is the sweet spot |
| Mouse sensitivity | `MainActivity.kt` | 2.5x | Increase for big monitors |
| Mouse throttle | `MainActivity.kt` | 50ms | Lower = smoother, more Firebase writes |

---

## How It Works (Data Flow)

```
Android Touch
    │
    ▼
Firebase Realtime DB
  users/{uid}/commands/
    ├─ mouse_x: 450
    ├─ mouse_y: 300
    ├─ click: "left"
    ├─ keyboard: ""
    └─ system: "none"
    │
    ▼
Python Agent (polling every 100ms)
  pyautogui.moveTo(450, 300)
  pyautogui.click()
    │
    ▼
Firebase Storage
  screens/{uid}/latest.jpg
    │
    ▼
Firebase Realtime DB
  users/{uid}/telemetry/screen_url: "https://..."
    │
    ▼
Android Glide → ImageView
```

---

## Troubleshooting

**Mouse not moving?**
- Check `serviceAccountKey.json` is in the right folder
- Verify `FIREBASE_DB_URL` is correct in `agent.py`
- Make sure PyAutoGUI is installed: `pip install pyautogui`

**Screen not showing on phone?**
- Check Firebase Storage rules allow public reads
- Verify `STORAGE_BUCKET` is correct
- Check internet connection on both devices

**High latency?**
- Reduce `JPEG_QUALITY` to 25–30
- Increase `STREAM_INTERVAL_SEC` to 0.5
- Make sure both devices are on fast internet

**App crashes on Android?**
- Add `google-services.json` to `app/` folder
- Make sure all Gradle dependencies are synced
