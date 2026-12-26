# KIZILVOX — how to use it (no coding needed)

Two phones can't talk directly, so one tiny helper ("relay") has to run online.
This puts everything online for FREE, and the SAME setup serves both the KITTEN
page and the BEAR page. Takes about 10 minutes, once.

Passwords to open the pages:  KITTEN = HSZUZJ   •   BEAR = ZZIBZM
Channels (pick the same on both):  MERIJAAN  •  JANEASK  •  ROOHEM

------------------------------------------------------------------
STEP 1 — Put the files on GitHub (free, no coding)
------------------------------------------------------------------
1. Go to github.com and make a free account.
2. Click the + (top right) → "New repository". Give it a name like "kizilvox".
   Choose "Public", click "Create repository".
3. On the next page click "uploading an existing file".
4. Drag in these files from the KIZILVOX-Web folder:
      kizilvox-bear.html
      kizilvox-kitten.html
      web-relay.py
      requirements.txt
      Procfile
   Then click "Commit changes".

------------------------------------------------------------------
STEP 2 — Turn it on with Render (free, gives you an https link)
------------------------------------------------------------------
1. Go to render.com and sign up — choose "Sign in with GitHub".
2. Click "New +" → "Web Service".
3. Pick the "kizilvox" repository you just made. Click "Connect".
4. Render fills everything in by itself (it reads the Procfile). Scroll down,
   make sure the plan is "Free", and click "Create Web Service".
5. Wait about 2 minutes. At the top you'll get a web address like
      https://kizilvox-xxxx.onrender.com
   That link is your app. Copy it.

------------------------------------------------------------------
STEP 3 — Open it on the two phones
------------------------------------------------------------------
- KITTEN's phone: open   <your link>/kitten     password  HSZUZJ
- BEAR's phone:   open   <your link>/bear        password  ZZIBZM
  (Tip: tap the share icon → "Add to Home Screen" so it feels like an app.)

------------------------------------------------------------------
STEP 4 — Connect the two phones (do this once)
------------------------------------------------------------------
1. BEAR: open the app (added to the Home Screen) and leave it — it LISTENS on all
   three channels and shows "LISTENING".
2. KITTEN: Settings → CHANNEL → tap one (MERIJAAN / JANEASK / ROOHEM).
   BEAR instantly gets a notification + banner "KITTEN is connecting on <channel>".
3. BEAR taps "Join <channel>". The two phones pair, and from then on EACH phone is
   bound to the other's device — only your two paired devices can connect on that
   channel; any other device is blocked. (No passphrase to remember.)
4. To chat: on the Chat tab, type one of the unlock words to reveal the conversation:
   chicken, mutton, red apple, beyimm, hatunem
5. To call: on the "Chat" tab tap the "Call" button at the top. The other phone
   rings — tap Answer. Tap "End call" to hang up.

That's it. From now on you just open the links and chat.

------------------------------------------------------------------
Good to know
------------------------------------------------------------------
- The free Render plan "sleeps" after 15 minutes of no use, so the FIRST time
  you open it after a while it may take up to a minute to wake up. After that
  it's instant. If you want it always-on, Render has a paid plan (~$7/month).
- Everything is end-to-end encrypted: the relay only passes scrambled data and
  can't read your chats or see your location.
- Want your own web addresses (like kitten.yourname.com) instead of the long
  Render link? That's an optional extra you can add in Render later — ask and
  I'll walk you through it.

Just want to try it on your computer first? Install Python, then in this folder
run:  python3 web-relay.py   and open  http://localhost:8800/kitten  and
http://localhost:8800/bear  in two browser windows.
