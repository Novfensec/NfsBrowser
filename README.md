# NfsBrowser

Android browser written in Python (Kivy + CarbonKivy) using an off-screen Android `WebView` (`nfswebview`) rendered into an OpenGL ES external texture and bridged via Pyjnius.

> [!NOTE]
> Closed testing on Google Play:
> - Google Group: https://groups.google.com/g/nfsbrowser
> - Testing opt-in: https://play.google.com/apps/testing/com.novfensec.nfsbrowser
> - Play Store: https://play.google.com/store/apps/details?id=com.novfensec.nfsbrowser

<p align="center">
  <img src="assets/overview.png" alt="NfsBrowser Screenshots" width="100%">
</p>

## Stack

- **UI:** Python 3.13+, Kivy 2.3.1, CarbonKivy, component auto-registration in `src/nfsbrowser/registers.py`
- **WebView:** `nfswebview` (Python `NfsWebviewWidget` + Java `com.novfensec.embeddedwebview.NfsWebview` via Pyjnius)
- **Packaging / Android toolchain:** `uv` + `ksproject` (Gradle + CPython + SDL2 bootstrap, `minSdk 24`, `targetSdk 36`, `arm64-v8a`)

## How It Works

### 1. Off-Screen WebView Rendering (`nfswebview`)
- `NfsWebview` creates a `SurfaceTexture` -> `Surface` -> `DisplayManager` `VirtualDisplay` (`NfsWebViewDisplay`) -> `Presentation` hosting an `android.webkit.WebView`.
- `NfsWebviewWidget` allocates an OpenGL `GL_TEXTURE_EXTERNAL_OES` texture (`oes_texture`), attaches the `SurfaceTexture` (`attachGL(oes_texture.id)`), and renders it into a Kivy `Fbo` (`OES_FRAGMENT_SHADER`).
- When WebView produces a frame, `SurfaceTexture.OnFrameAvailableListener` notifies `FrameReadyCallback` (`Clock.create_trigger`), which calls `updateTexImage()` on Kivy's GL thread and marks the `Fbo` and `canvas` dirty.
- Kivy touch events inside `NfsWebviewWidget` flip the Y coordinate (`height - (touch.y - y)`) and forward `MotionEvent` actions to `webView.dispatchTouchEvent(...)`.

### 2. WebView Clients & Modals
- **Navigation & Deep Links (`NfsWebViewClient`):** Intercepts non-`http`/`https` schemes (`tel://`, `mailto:`, app links) and launches `Intent.ACTION_VIEW`. Tracks URL and favicon updates; favicons are cached on disk (`fav_<domain>.png`, capped at 50 files).
- **Downloads (`NfsDownloadListener`):** Sends download metadata to Python (`DownloadRequestModal`). Confirmed downloads route to `executeDownload()`: standard URLs use `DownloadManager`, `data:` URIs decode Base64 directly, and `blob:` URLs extract data via injected `fetch()` + `FileReader` JS (`NfsBridge.processBlobDownload`). Storage permission (`WRITE_EXTERNAL_STORAGE`) is requested only on Android `< API 29`.
- **File Uploads (`NfsWebChromeClient.onShowFileChooser`):** Launches an Android picker via `FileChooserFragment` (supporting single and multi-file selection) and returns the resulting `Uri[]` to `ValueCallback<Uri[]>`.
- **Site Permissions (`PermissionRequest` / Geolocation):** `onPermissionRequest` and `onGeolocationPermissionsShowPrompt` queue requests into `PermissionRequestModal`. Only when the user approves does Java request the underlying OS permission (`CAMERA`, `RECORD_AUDIO`, `ACCESS_FINE_LOCATION` / `ACCESS_COARSE_LOCATION`) via `PermissionFragment`.
- **Context Menu, Tabs & Fullscreen:** Long-press hit tests (`IMAGE_TYPE`, `SRC_ANCHOR_TYPE`, `SRC_IMAGE_ANCHOR_TYPE`) open `ContextMenuModal`. `onCreateWindow` extracts the target URL via a temporary WebView and dispatches `on_new_tab_request`. `onShowCustomView` attaches fullscreen video to the Activity `DecorView` in landscape immersive mode.

### 3. Keyboard / IME Bridging
Because Kivy uses SDL2 (whose `DummyEdit` breaks Android IME composition and suggestions) and the `WebView` runs off-screen in a `Presentation`, keyboard input uses two 1×1 Android proxy views:
- **Kivy inputs (`.java/org/novfensec/android/KeyboardProxy.java` + `NativeTextInput`):** `app.py` patches `WindowSDL.request_keyboard` / `release_keyboard` (`_patch_window_sdl`) to suppress SDL's soft keyboard. Focusing a `NativeTextInput` activates `org.novfensec.android.KeyboardProxy`, exposing a real `BaseInputConnection` (autocorrect, suggestions, gesture typing, composing text, selection sync). `WebviewScreen`'s URL bar (`url_input`) caps length at `max_length: 128` to avoid exceeding GPU `GL_MAX_TEXTURE_SIZE` on long URLs.
- **Webpage inputs (`NfsWebview.KeyboardProxyView`):** `onPageFinished` injects `focusin` / `click` / `focusout` listeners (once per document via `window.__nfsKeyboardHooksInstalled`) that open `NfsWebview.KeyboardProxyView` only for editable text fields (`textarea`, `contentEditable`, and `input` types `text`, `search`, `url`, `tel`, `email`, `password`, `number`), ignoring `file`, `button`, `checkbox`, etc. Text edits dispatch into the page via `document.execCommand('delete' / 'insertText')`.
- Both proxy views disable focusability when idle, clear focus on IME dismissal (`onKeyPreIme` / `dispatchKeyEvent`), and return Android view focus to `android.R.id.content` (`SDLSurface`) so Back key events keep reaching Kivy.

### 4. Background Media Playback & Notifications
- On `on_pause()`, `app.py` checks `AudioManager.isMusicActive()`. If media is playing:
  - `NfsWebview` frame listener updates pause (`_set_webview_texture_updates(False)`), WebView execution stays alive, and partial `WakeLocker` + `WifiLocker` are acquired.
  - If notifications are enabled, `MediaPlaybackService` + `MediaSessionBridge` start a foreground `MediaStyle` notification with Play/Pause/Prev/Next/Seek controls polling `<video>`/`<audio>` and `navigator.mediaSession` every 1500 ms.
- If no media is playing, `current_webview.pause_webview()` pauses WebView timers and execution.
- On `on_resume()` (and `Window.on_restore`), locks and the media notification are released, `setOnFrameReadyListener` is re-attached, `NfsWebview.refreshAfterResume()` resumes/invalidates WebView, and `update_gl_surface()` + `_rebind_texture()` refresh the texture.

### 5. Permissions, Back Navigation & Persistence
- **Permissions:** Only `POST_NOTIFICATIONS` (on Android 13+ / API 33+) is requested at startup (`startup_permissions` in `libs/android/permission.py`). The `Notifications` toggle in `SettingsScreen` persists `notifications_enabled` and requests/syncs `POST_NOTIFICATIONS`.
- **Back keybinding:** `AndroidManifest.tmpl.xml` sets `android:enableOnBackInvokedCallback="false"` (`targetSdk 36`) so Back reaches `SDLSurface` -> Kivy key `27`. `EntrypointScreenView.on_key_press` resolves Back in order: exit fullscreen WebView -> return to `"entrypoint screen"` -> `webview.go_back()` (only when `"webview"` tab is active) -> switch to `"home"` -> `moveTaskToBack(True)`.
- **Storage:** On Android, `config.json` (`libs/confighandler.py`) and `.accepted` are stored in `app.user_data_dir` (`Context.getFilesDir()`) so they survive APK updates/re-unpacking. On desktop, they use `src/nfsbrowser/data/config.json` and `app.directory/.accepted`.

## Project Layout

```text
.java/
  com/novfensec/embeddedwebview/NfsWebview.java   # Local override for nfswebview Java layer
  com/novfensec/nfsbrowser/MediaPlaybackService.java
  com/novfensec/nfsbrowser/MediaSessionBridge.java
  org/novfensec/android/KeyboardProxy.java        # Native IME bridge for Kivy NativeTextInput
src/nfsbrowser/
  app.py                                          # App lifecycle, SDL keyboard patch, media/bg state
  registers.py                                    # Auto-registers View/**/components/* in Kivy Factory
  libs/confighandler.py                           # JSON config (user_data_dir on Android)
  libs/android/                                   # notification, permission, loading, wakelocker, service_manager
  Model/                                          # Screen models
  View/
    EntrypointScreen/                             # HomeScreen, WebviewScreen, ProfileScreen, SettingsScreen
    DevSupportScreen/                             # Donation/support links
    components/                                   # NativeTextInput, DownloadRequestModal, ContextMenuModal,
                                                  # PermissionRequestModal, AgreementLayout, RoundedBoxLayout, SelectionItem
AndroidManifest.tmpl.xml                          # Manifest template (permissions, service, back opt-out)
build.tmpl.gradle.kts                             # Gradle template
pyproject.toml                                    # Dependencies and ksproject Android config
```

Note: `ksproject` overlays repo `.java/` sources on top of `site_packages/.java/` during build (`PipInstaller.install`), and Gradle's `copySitePackagesJava` copies them into `project_dist/gradle/app/src/main/java/`.

## Development & Build

```powershell
# Install dependencies (desktop)
uv sync

# Run desktop app (WebView rendering requires Android; desktop runs UI/KV shell)
uv run nfsbrowser

# Build debug APK
uv run ksproject android build

# Build and sign release AAB for Play Store
uv run ksproject android build release --bundle
uv run ksproject android sign --bundle
```

## License

AGPL-3.0 — see [LICENSE](LICENSE).
