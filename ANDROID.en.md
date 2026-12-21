# SOC console on Android

**Español** · **English**

The console runs **on your phone or tablet**, just like on the PC: no
internet needed to play, no accounts and no cost. It works with two
apps:

- **Termux**, which acts as the "engine": it runs the console's program
  (the *server*) inside the phone.
- **Chrome**, which shows the console. At the end you install it as one
  more app, with its icon and in full screen.

The guide has three parts:

1. **Install** (once only, about 15 minutes with a good connection):
   steps 1 to 7.
2. **Use it every day**: tap a shortcut and open the app (steps 8 and
   9).
3. **If something doesn't work**: what to do if Android closes the
   console, and other common problems.

You need Chrome and Android 11 or higher (Termux from Google Play), or
Android 7 or higher if you install Termux from F-Droid (step 1).

### Five words you will read

- **Terminal:** a black screen where you give orders to the phone by
  typing them. Termux is a terminal.
- **Command:** every order you type, for example `ls`. It runs when you
  press **Enter** (the "go" or "↵" key on the keyboard).
- **Folder:** same as on the PC. The project lives in a folder called
  `Practicas_Analista_SOC`.
- **Server:** the console's program. While it runs in Termux, Chrome can
  show it; if it closes, the console won't load.
- **Repo** (repository): the project folder as it is published on
  GitHub. "Downloading the repo" means copying it to your phone.

---

# Part 1 — Install (once only)

## 1. Install Termux

**The simplest: Termux from Google Play.** Since October 2024 the Play
version is maintained again and ships the step 5 widget integrated,
with no other app
([termux-play-store](https://github.com/termux-play-store)).
It requires Android 11 or higher.

**Alternative: Termux from F-Droid**
(https://f-droid.org/packages/com.termux/), for Android 7 to 10 or if
you prefer F-Droid. In that case the step 5 widget is a separate app,
**Termux:Widget**, also from F-Droid.

> Don't mix stores: Termux and its add-ons must come from the same
> place. If Termux is from Play and Termux:Widget from F-Droid, the
> widget reports «$PREFIX directory is not accessible» and does not
> work. To switch stores you have to uninstall everything, and that
> wipes what is inside Termux: export your progress first (section
> "Moving your progress between PC and phone").

## 2. The minimum of the terminal

Open Termux. You will see a welcome text and below it a line ending
in `$`: that's where you type. This is enough for the whole guide:

- **Copying and pasting the commands from this guide:** copy the
  command from here, and in Termux **press and hold** on the screen →
  **Paste** (in English, *Paste*). Then press **Enter**. It is safer
  than typing it: one extra space or letter and the command won't run.
- **Waiting:** some commands take a while. When the line with `$`
  appears again, it finished and you can type the next one.
- **If it asks you something** with `[Y/n]` or `[y/N]`: type `y` and
  press Enter (that's "yes"). If it shows a long question about a
  configuration file, press Enter to keep the option that is already
  selected.
- **The extra key row** (ESC, CTRL, ALT, arrows) is above the keyboard.
  `Ctrl+C` cuts whatever is running: tap `CTRL` and then the letter
  `C`.

Three commands to move between folders (like opening and closing folders
in the file explorer):

| Command | What it does | Example |
|---|---|---|
| `pwd` | Tells you which folder you are in. | `pwd` → `/data/data/com.termux/files/home` |
| `ls` | Lists what is in the folder you are in. | `ls` → `Practicas_Analista_SOC` |
| `cd` | Enters a folder. `cd ..` goes up one; `cd` alone returns to your home folder. | `cd Practicas_Analista_SOC` |

> If a project command tells you `No such file or directory`, it is
> almost always because you are not inside the project folder. Enter
> with `cd ~/Practicas_Analista_SOC` and try again (`~` is your home
> folder in Termux).

## 3. Install Python and git

Python is the language the console is made of; git is the program that
downloads the project and later keeps it updated. In Termux, one
command at a time:

```bash
pkg update
```

```bash
pkg install python git
```

Both can take a few minutes and ask questions: answer as step 2 says
(`y` + Enter, or Enter alone).

## 4. Download the project

First the repo is copied to your phone, then you enter its folder and
finally you install PyYAML, the only extra thing the console needs:

```bash
git clone https://github.com/Briancybersecurity17/Practicas_Analista_SOC.git
```

```bash
cd Practicas_Analista_SOC
```

```bash
pip install pyyaml
```

To check it went fine, type `ls`: you must see, among other things,
`console`, `scenarios` and `ANDROID.md`.

## 5. Create the one-tap shortcut (Termux widget)

The shortcut starts the console and opens it, without typing anything.
It is set up only once:

1. **Put the widget on the home screen:** press and hold an empty spot
   of the home screen → **Widgets** → find **Termux** and drag it onto
   the screen.
   - Termux from **Google Play**: the widget already comes with the
     app, there is nothing to install.
   - Termux from **F-Droid**: install **Termux:Widget** first, also
     from F-Droid.
2. **Create the shortcut.** Copy and paste these three commands into
   Termux, one at a time, pressing Enter after each one (the middle one
   is long: copy it in full):

   ```bash
   mkdir -p ~/.shortcuts
   ```

   ```bash
   printf '#!/data/data/com.termux/files/usr/bin/bash\nexec bash "$HOME/Practicas_Analista_SOC/scripts/android/start-soc.sh"\n' > ~/.shortcuts/start-soc.sh
   ```

   ```bash
   chmod +x ~/.shortcuts/start-soc.sh
   ```

   What they do: they create a special folder that the widget reads
   (`~/.shortcuts`), put inside it a small file that calls the
   project's startup script, and give it permission to run. It has to
   be a real file in there: the widget does not show files whose real
   path is outside `~/.shortcuts` or `~/.termux`, so a symlink to the
   repo would not appear
   ([Termux:Widget README](https://github.com/termux/termux-widget)).
   Since the shortcut only calls the repo's script, every update
   (step 9) updates it too.
3. **Refresh the widget** if it was already on the screen: tap its
   refresh button (the circular arrow) and **start-soc.sh** appears.

## 6. First start

Tap **start-soc.sh** on the widget. Termux opens for a few seconds,
starts the console and then opens Chrome at `localhost:8099`. The first
time it may take a bit longer. If you see the console's home screen, it
worked.

The shortcut also asks Android not to sleep the console with the screen
off (the *wake lock*) and saves the server's messages in
`~/soc-server.log`, in case something fails.

<details>
<summary>Without the widget: starting it by hand</summary>

In Termux, one command at a time:

```bash
cd ~/Practicas_Analista_SOC
```

```bash
termux-wake-lock
```

```bash
python console/server.py
```

When you see `http://127.0.0.1:8099`, open **Chrome** and go to
`localhost:8099`. Keep Termux open in the background: if you close it,
the console closes too. To stop it, go back to Termux and press
`Ctrl+C`.

</details>

## 7. Install the SOC app (full screen)

With the console open in Chrome (step 6):

1. Tap Chrome's `⋮` menu (top right).
2. Choose **Install app**. If it doesn't show, choose **Add to Home
   screen** and then **Install**.
3. Confirm. A **SOC** icon lands on the home screen and in the app
   drawer.

Opened from that icon, the console takes up **the whole screen**,
without Chrome's address bar, like any other app. You can rotate the
phone: landscape fits more information.

> The SOC app is just the "window": for it to load, the console has to
> be running in Termux. That's why, every day, first the shortcut and
> then the app (step 8). If you open it without the console running, it
> shows you how to start it.

---

# Part 2 — Use it every day

## 8. Open and close the console

**Open:**

1. Tap **start-soc.sh** on the widget. If the console was already
   running, it says so and opens it anyway.
2. Open the **SOC** app (or stay in the window the shortcut opened).

**Close:** not needed; you can leave it running and come back whenever
you want. If you want to shut it down completely (for example, to save
battery), open Termux and type:

```bash
pkill -f console/server.py; termux-wake-unlock
```

Your progress saves itself while you play: shutting it down erases
nothing.

## 9. Update

**The app tells you when there is a new version.** When you open it,
«There is an update» appears with the list of improvements: tap
**Update**. The app restarts itself in a few seconds and shows you the
What's New. If it doesn't come back on its own, tap the **start-soc.sh**
shortcut on the widget. Without internet the app works the same: it
only says it couldn't check for a new version.

Alternative, from Termux:

```bash
cd ~/Practicas_Analista_SOC
```

```bash
git pull
```

and start the console again. In both cases your progress is untouched:
it is not in the repo, it lives in your phone's `progress/` folder.

---

# Part 3 — If something doesn't work

## 10. If Android closes the console

**Do this only if it happens to you:** if the console stops loading a
while after leaving it in the background, or with the screen off. Many
people don't need it.

Android kills background processes to save battery, and Termux is among
the first affected. If Chrome stops connecting to `localhost:8099`, or
Termux shows `[Process completed (signal 9)]`, the system closed the
server. Prevention comes in layers: **A always**, **B only if your
Android is 12 or higher**, and **C** depending on your phone's brand.

> Menu names change with the brand and Android version. Where the
> sources don't match or don't give an exact path, we say so: in that
> case search for the option's name with the Settings magnifier.

### Layer A: wake lock (all phones)

`termux-wake-lock` asks Termux to keep the CPU awake
([command source](https://github.com/termux/termux-tools/blob/master/scripts/termux-wake-lock.in);
[usage example in Termux:Boot](https://github.com/termux/termux-boot)).
It ships in the `termux-tools` package, which is essential and already
installed with Termux: there is nothing to install. The step 5
`start-soc.sh` shortcut already runs it by itself; to release it, run
`termux-wake-unlock`.

Careful: the wake lock **alone is not enough**. There are reports of
Termux processes killed on Android 15 even with wake lock, battery on
"No restrictions" and the app pinned in recents
([termux-app #5150](https://github.com/termux/termux-app/issues/5150),
a Motorola case; that report was closed with no explanation from the
maintainer). Hence layers B and C.

### Layer B: "phantom process killer" (Android 12 or higher)

Since Android 12, the system kills an app's child processes when there
are more than 32 of them, or when they burn a lot of CPU with the app
in the background; in Termux it shows as
`[Process completed (signal 9)]`
([termux-app #2366](https://github.com/termux/termux-app/issues/2366)). If
your Android is 11 or lower, skip this layer.

- **Android 14 or higher (no computer needed):** first enable **developer
  options**: tap **Build number** 7 times until a notice appears that
  you are now a developer (in English, `You are now a developer!`).
  Where that "Build number" sits changes by brand (for example, on a
  Samsung it is inside "Software information"; on a Pixel, in "About
  phone"): use the Settings magnifier and search "Build number"
  ([Android Developers](https://developer.android.com/studio/debug/dev-options)).
  Then go to Settings → System → **Developer options** and enable
  **"Disable child process restrictions"**. On "pure" Android (like a
  Pixel's) it is further down under the *Apps* section of that same
  Developer options screen; on Samsung, Xiaomi and other brands it may
  be named differently or be somewhere else. In Spanish it usually
  shows as "Desactivar restricciones de procesos secundarios": search
  for "child process" or "procesos" with the Settings magnifier. If you
  later disable developer options, this setting turns itself off
  ([agnostic-apollo's Termux guide](https://github.com/agnostic-apollo/Android-Docs/blob/master/en/docs/apps/processes/phantom-cached-and-empty-processes.md):
  Settings → System → Developer options;
  [Andronix](https://docs.andronix.app/android-12/andronix-on-android-12-and-beyond):
  the *Apps* section, noting that other brands name it differently).
- **Android 12L and 13 (requires `adb`):** this command disables the
  killer entirely
  ([agnostic-apollo](https://github.com/agnostic-apollo/Android-Docs/blob/master/en/docs/apps/processes/phantom-cached-and-empty-processes.md)):

  ```bash
  adb shell "settings put global settings_enable_monitor_phantom_procs false"
  ```

- **Android 12 (plain, requires `adb`):** that setting does not exist;
  only the limit of 32 processes can be raised (processes burning a lot
  of CPU may keep dying)
  ([agnostic-apollo](https://github.com/agnostic-apollo/Android-Docs/blob/master/en/docs/apps/processes/phantom-cached-and-empty-processes.md)):

  ```bash
  adb shell "/system/bin/device_config put activity_manager max_phantom_processes 2147483647"
  ```

  If the value goes back to 32 after a while or after a reboot, Google
  Play Services is overwriting it; the same source and Andronix add a
  third command for that case (`device_config set_sync_disabled_for_tests
  persistent`) and warn that disabling config sync has trade-offs
  ([Andronix](https://docs.andronix.app/android-12/andronix-on-android-12-and-beyond)).

How to run `adb`: from a PC over USB with USB debugging enabled, or
from the phone itself with *Wireless debugging* and `pkg install
android-tools` in Termux (`adb pair` and `adb connect`)
([Andronix](https://docs.andronix.app/android-12/andronix-on-android-12-and-beyond)).
Andronix clarifies he did not test these commands himself: they come
from Termux's documentation. If something fails, don't keep guessing:
read the thread
[termux-app #2366](https://github.com/termux/termux-app/issues/2366).

### Layer C: battery saving by brand

All the routes below come from
[dontkillmyapp.com](https://dontkillmyapp.com) (the site has no last-updated
date) and may vary with your Android version or the manufacturer's
layer. Do this with **Termux** as the chosen app. Also, on any brand,
you can **pin Termux in the recents list** (lock) so that "clear all"
doesn't close it.

**Xiaomi / Redmi / POCO (MIUI and HyperOS)**
([dontkillmyapp.com/xiaomi](https://dontkillmyapp.com/xiaomi); that page
doesn't mention HyperOS, so on HyperOS search for the same options by
name):

- *Autostart:* on MIUI 14, Settings → Apps → Termux → App permissions →
  **Autostart in background**; on older versions, **Security** app →
  Permissions → Autostart → enable Termux.
- *Battery:* **Security** app → Battery → App battery saver → Termux →
  **No restrictions**.
- *Recents:* in the recent apps view, drag the Termux card down until
  the lock appears (on some models, long-press the card → lock).

**Samsung (One UI)**
([dontkillmyapp.com/samsung](https://dontkillmyapp.com/samsung)):

- Check the sleeping apps lists: on Android 11 they are in Settings →
  Battery → **Background usage limits**; on Android 9/10 (depending on
  the menu version), in Device care → Battery → *Sleeping apps* /
  *Apps that won't be put to sleep*. Termux must **not** be in
  *Sleeping apps* nor in *Deep sleeping apps*, and it's worth adding it
  to the list of apps that are **never** put to sleep, if your phone
  has one (the page names it for Android 11 to 13, but only describes
  it in text on Android 9/10; for Android 13 onward it only shows
  screenshots, so if your menu doesn't match, search "sleep" in
  Settings).
- Turn off **"Put unused apps to sleep"** (on older versions,
  "Disable unused apps automatically"); otherwise Samsung can put
  Termux back to sleep a few days after you woke it up.
- Also, on Android 11: Settings → Apps → Termux → Battery →
  **Battery optimization** → All apps → Termux → **Don't optimize**.
  On Android 13 the page gives no text steps; search for the same
  option per app.
- Samsung can put apps back into those lists after a system update: if
  the server starts dying again, check.

**Motorola**
([dontkillmyapp.com/motorola](https://dontkillmyapp.com/motorola)):

- Settings → Apps → Termux → **App battery usage** → allow background
  usage and choose **Unrestricted**.
- Settings → Battery → **Adaptive Battery**: the page flags it as
  aggressive with "lightly used" apps; try turning it off.
- Settings → Battery → **Optimize battery while idle**: the page says
  it can close apps even when off; its only fix is removing the
  `com.motorola.batterycare` package with `adb`, an advanced step we
  don't cover here.
- Settings → Apps → Termux → Advanced → Battery → *Background
  restriction*: if it says restricted, tap and choose **Remove**.

**Other brands (Oppo, Vivo, realme, OnePlus, Huawei, Honor, Google
Pixel, etc.)**: find your brand on
[dontkillmyapp.com](https://dontkillmyapp.com), which has a page per
manufacturer, and do the same: Termux battery on "No restrictions",
autostart allowed and Termux out of any "sleeping" apps list.

### How to know it worked

With the console open, switch to another app for a few minutes (with
the screen off included), go back to Chrome and reload
`localhost:8099`. If it responds, it stuck. If it doesn't respond, look
at `~/soc-server.log` and open Termux: if you see `signal 9`, review
layer B.

## Moving your progress between PC and phone

Each device's progress is independent. To carry it from one to the
other: **Options → Progress between devices**.

1. On the source device, tap **Export progress**: it downloads a file
   `soc-progreso-AAAA-MM-DD.zip` (on Android, to Chrome's downloads
   folder). API keys don't travel: load them again on each device.
2. Move the zip to the other device (USB cable, cloud, however you
   like).
3. On the destination, tap **Import progress…** and pick the zip. The
   console shows what it brings (date, cases, exams passed) and asks for
   confirmation.

Careful: importing **replaces** the device's progress, it doesn't merge
it. If the zip brings a case your version doesn't have, the console
says so: update the app (step 9: it offers it when you open it, or with
`git pull`) and try again.

**Undoing an import.** Before replacing anything, the console saves your
previous progress as a zip in `progress/backups/` (for example
`progress/backups/20261214-211640.zip`), and the "Progress imported"
message tells you the name. To go back, import that same zip with
**Import progress…**. In Termux that folder is
`~/Practicas_Analista_SOC/progress/backups/`. To pick it from Chrome:

- In Android's file picker look for **Termux** among the storages
  (Termux registers as a documents provider, with your home folder as
  root) and navigate to `Practicas_Analista_SOC` → `progress` →
  `backups`
  ([Termux source](https://github.com/termux/termux-app/blob/master/app/src/main/java/com/termux/filepicker/TermuxDocumentsProvider.java)).
  If your picker doesn't show it, use the other way:
- Once only, `termux-setup-storage` (grants permission and creates
  `~/storage`;
  [Termux wiki](https://wiki.termux.com/wiki/Termux-setup-storage)). Then
  copy the backup to Downloads and pick it from there:

  ```bash
  cp ~/Practicas_Analista_SOC/progress/backups/20261214-211640.zip ~/storage/downloads/
  ```

## Recommended, not required: Bluetooth keyboard

KQL/SPL queries are long text with symbols (`| where ... == "..."`).
They can be typed on the touch screen, but for long investigation
sessions a Bluetooth keyboard is much less tiring.

## If something fails

- **`pkg update` or `pkg install` gets stuck on a question:** answer
  `y` and Enter, or Enter alone if it's a long question about a
  configuration file (step 2).
- **`git: command not found` or `python: command not found`:** step 3
  is missing. Run `pkg install python git`.
- **`No such file or directory`:** you are not in the project folder.
  Run `cd ~/Practicas_Analista_SOC` and try again. If it says that
  folder doesn't exist either, step 4 is missing (`git clone`).
- **The shortcut says «I can't find …/Practicas_Analista_SOC»:** the
  project is not in your home folder under that exact name. Repeat step
  4 without changing folder before the `git clone`.
- **The shortcut says «The server closed on startup»:** check what
  happened with `cat ~/soc-server.log`. If it mentions `yaml`,
  `pip install pyyaml` is missing (step 4, inside the project folder).
- **The widget doesn't show start-soc.sh:** tap the widget's refresh
  button. If it still doesn't appear, repeat the three commands from
  step 5.
- **Chrome or the SOC app don't load:** the console isn't running. Tap
  the widget's shortcut. If it happens often even after you started it,
  Android is closing it: see step 10.
- **«Install app» doesn't show in Chrome:** go to `localhost:8099` (not
  some other address) with the console running and wait for it to load
  fully before opening the `⋮` menu.
- **Viewing it from another device on your network** (optional):
  `python console/server.py --host 0.0.0.0`. The console **has no
  login**: anyone on that network can enter. Use it only on a trusted
  network. From the other device open it **by the IP** of the machine
  running the server (for example `http://192.168.1.20:8099`): by a
  machine name (`http://mi-pc.local:8099`) the server answers 403
  "Host not allowed", because it only accepts `localhost` and IP
  addresses.
