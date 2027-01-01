# Agent team

**[Try the live demo](https://harsha56858.github.io/my-offfice/)** (a recorded sample run in your browser: no AI, no accounts, nothing is posted)

You write one request. A lead agent divides it among specialists, they work at the same time, big parts are
divided again among sub-agents, and the lead combines everything into one answer.

Team: researcher, strategist, content writer, image maker, video maker, Instagram manager, YouTube manager,
comment replier, money agent.

## Start

You need Python 3.12 or newer, and ffmpeg for videos. It was built and tested on Windows.

```
git clone https://github.com/Harsha56858/my-offfice.git
cd my-offfice
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8765. On Windows you can double-click `start.bat` instead. Choose **Demo** first: it is free and uses no AI.
Everyone connects their own accounts and keys; none come with this project.

## Connect the real things

Press **Connect accounts** in the dashboard: log in with Claude or Google, or paste a token or key. Each one is optional,
and they are saved in `.env` on this PC. (You can also copy `.env.example` to `.env` and fill it in by hand.)

| What | What you need |
|---|---|
| Brain | Press **Log in with Claude** under Connect accounts (uses your Claude plan's limits; this login is separate from Claude Code in your terminal), **or** set `ANTHROPIC_API_KEY` (paid per use) |
| AI images and video | `FAL_KEY` from fal.ai (paid per use). Without it you get designed cards and a camera move made by ffmpeg |
| Instagram | A Business or Creator account in a Meta business portfolio, and a token from "API setup with Unified login" |
| YouTube | A Google Cloud OAuth client and refresh token with the `youtube.upload` and `youtube.force-ssl` scopes |

Good to know:
- Instagram takes pictures only from a public web link, so the free cards must be posted by hand. AI pictures from fal.ai have a link. Videos go straight from this PC.
  With `IG_HOST=graph.facebook.com`, reels can be uploaded straight from your PC.
- YouTube uploads are private unless you choose otherwise in the outbox.
- To use another image or video model, change `FAL_IMAGE_MODEL` or `FAL_VIDEO_MODEL`. The video model must accept
  `prompt` and `image_url`.

## The 3D office

Every agent has a desk. People type while their agent works, raise a hand when they need you, cheer and carry their work to
the next desk when done, and sub-agents walk in through the door. Click someone to see their work; drag to look around.
It is built in code with three.js (MIT licence, in `static/vendor`) and needs no internet.

## Safety

- Nothing is posted or replied until you approve it in the outbox. Each item is sent at most once.
- Paid image and video models ask you first, every time.
- The dashboard is reachable only from this PC, unless you put it online, where it needs a password. Never commit or share `.env`.
- The money agent finds clients, offers and pitches. It does not trade, bet or promise income.

## Change the team

Agents are defined in `agents/roster.py`. Results are saved in `data/`. Run the tests with `python -m pytest`.

## Voice

- **Speak your task** types what you say (English, Hindi or Telugu). End with "start the team" to begin. It uses the browser's own speech service (open the page in Edge or Chrome, not in the Claude app's browser pane, which blocks the microphone), so your speech may be sent to the browser's maker (Microsoft for Edge, Google for Chrome).
- **Agent voices**: the team discusses your task aloud in the planning meeting, then speaks when work starts, is handed over or needs you. Subtitles and the **Team chat** show the same words, also with voices off. Some voices are made online by the browser's maker too. Turn them off with the same button.

## Google says "Access blocked"

Your Google app is in "Testing". Open https://console.cloud.google.com/auth/audience, add your Gmail address under **Test users**, and log in again.

## My videos

The **My videos** tab in the outbox lists finished videos from `data/library.json` and plays them from where they are. **Prepare for YouTube** puts one under "To approve"; nothing is uploaded until you approve it. **Prepare for Instagram** does the same for a reel; Instagram posts are public at once. Files over Instagram's limits are sent as a lighter temporary copy. **Open folder** copies the caption and shows the file, to post by hand.

The list is empty until you make `data/library.json`:

```json
{"folder": "C:/path/to/videos", "videos": [
  {"id": "my-reel", "file": "my-reel.mp4", "title": "My first reel", "group": "Reels",
   "text": "Caption to post", "tags": ["ai"], "note": "", "ai": false, "thumb": 2}
]}
```

`ai` says whether the video is AI-made, `note` is a warning shown before posting, and `thumb` is the second used for the picture.

## Movie view

Choose an agent in **View their work** (or click a character). The camera films them as they walk, work and hand things over. With no work to do, they take breaks.

## Put it online (Docker and Render)

- Try the image here: `docker build -t my-office .`, then `docker run -p 127.0.0.1:8080:8765 -e APP_PASSWORD="at least 12 characters" my-office` and open http://localhost:8080.
- On Render: **New > Blueprint**, choose this repository. Then open the service's **Environment** page: copy `APP_PASSWORD` to log in, and use **Add from .env** to add your keys.
- The brain online is the Claude API, which is paid per use. Claude Code and **My videos** stay on the PC.
- On Render's free plan the app sleeps when unused and forgets the outbox and results when it restarts. Run only one copy for your accounts at a time, so a comment is not answered twice.
- To log in to YouTube online, use a Google client of type "Web application" with the redirect `https://YOUR-NAME.onrender.com/oauth/youtube`. Copying the `YT_` values from your PC needs no new login.

## The live demo

`python demo/build.py SOME_NEW_FOLDER` records the free demo and builds it as a plain website. It reads no keys, accounts or saved data. The result is published from the `gh-pages` branch.

## Licence

MIT, see [LICENSE](LICENSE). Ideas and fixes are welcome as issues or pull requests.
