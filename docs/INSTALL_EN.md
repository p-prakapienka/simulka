---
title: "Simulka AI {{VERSION}}: how to install"
lang: en
---

# Simulka AI: how to install

*Version {{VERSION}}*

Simulka AI lets your Sims really talk. You type what your Sim says, and the other Sim answers in their own personality, mood and relationship, and remembers what you talked about before.

It's **free**: it uses Google's free AI with your own free key. Setting it up takes about **5 minutes**, once.

---

## Step 1. Copy the mod into your Mods folder

1. Unzip `Simulka_v{{VERSION}}.zip` (Windows: right-click → **Extract All…**; Mac: double-click).
2. Open your Mods folder:
   * **Windows:** **File Explorer** → **Documents** → **Electronic Arts** → **The Sims 4** → **Mods**
     (with OneDrive it may be under **OneDrive** → **Documents** → …).
   * **Mac:** **Finder** → **Documents** → **Electronic Arts** → **The Sims 4** → **Mods**.
3. Copy the whole **`Simulka`** folder into **Mods**.

```
Mods
 └─ Simulka
     ├─ Simulka.ts4script
     ├─ Simulka_Menu.package
     └─ Simulka_UI.package
```

`Simulka_UI.package` draws speech bubbles and thought clouds above Sims' heads. It's made for game version **1.130.87.1020**. If the game updates and something above Sims' heads looks wrong (or the bubbles stop), delete only `Simulka_UI.package` and wait for a new Simulka version: replies and thoughts keep showing in the top-right corner.

`Simulka_Menu.package` puts all the mod's options into one **Simulka AI** group in the menu you get when you click a Sim. If that menu looks wrong after a game update, delete only `Simulka_Menu.package`: the options then show one by one, as **Simulka AI: Talk…** and so on.

Your keys and your Sims' memories are kept separately, in a **`SimulkaData`** folder next to **Mods** (**Documents** → **Electronic Arts** → **The Sims 4** → **SimulkaData**). It appears after the first game start. Never delete it.

> Don't put it deeper inside other folders: the game only loads script mods at most one folder inside Mods.

---

## Step 2. Allow mods in the game

1. Start The Sims 4.
2. Menu (**…** at the top right) → **Game Options** → **Other**.
3. Tick **Enable Custom Content and Mods** and **Script Mods Allowed**.
4. Click **Apply Changes** and **restart the game**.

> After big game updates the game sometimes turns mods off again. If Simulka AI disappears after an update, repeat this step.

---

## Step 3. Get your free key

1. In your web browser, go to <https://aistudio.google.com/apikey> and sign in with your Google account.
2. Click **Create API key** (if it asks about a project, let it create a new one).
3. Click the copy button next to the key. It's a long text starting with `AIza…`.

No card needed. Keep the key private, like a password.

> Gemini doesn't work in your country (for example Russia or Belarus)? Skip to [Gemini doesn't work where you live](#no-gemini) below.

---

## Step 4. Enter the key in the game

1. Load a household.
2. **Click your own Sim** → **Simulka AI** → **Settings…** → **Gemini key…**
3. Paste the key (**Ctrl+V**, Mac: **Cmd+V**) and click **Save**.
4. After a few seconds you should see **Gemini: works**. Done! 🎉

> Tip: if you click another Sim before entering a key, Simulka AI shows the same steps and a button to enter it.

---

## How to play

**Click another Sim**, choose **Simulka AI** in the menu, and pick one of the options inside:

| Menu option | What happens |
|---|---|
| **Talk…** | Type what your Sim says (the box fits a few lines). Both lines appear in speech bubbles above the Sims and in the messages at the top right, with their portraits, so you can scroll back through the conversation. To keep talking, click **Reply…** under the other Sim's answer at the top right, or choose **Talk…** again: Sims remember what was said. |
| **Quick Chat…** | Pick *Tell a joke*, *Flirt*, *Compliment*, *Deep talk*, *Gossip*, *Comfort*, *Start an argument*, *Ask about their day*, *Talk about the weather*, *Discuss interests*, *Ask about hobbies* or *Ask what they dream about*. The AI writes both lines. To go on in your own words, click **Reply…** under the answer. *Flirt* is only offered where the game would allow it: not between relatives, not with children, and not between a teen and an adult. |
| **Thoughts** | Shows what that Sim is thinking right now in the top-right corner, with their portrait. The AI writes the thought from their mood, traits, family, your notes and their recent conversations, and Sims remember what they thought when they talk next. Works on your own Sim too. |
| **Memory & Notes…** | Shows what the AI knows about that Sim, including the personality traits it read from the game and their family and close people (spouse, parents, children, best friends, enemies) with how they are related. The AI knows these too, so Sims talk about their real family and friends. Add a note it always remembers about them (*"is secretly afraid of the dark"*), a note for the whole save (*"everyone in town is a vampire"*), delete notes, undo the last exchange, or make them forget the conversation. Works on your own Sim too. |
| **Notes** | Shows that Sim's traits, family and close people, and your notes about them in the blue window at the top right, with their portrait, plus the story notes for this save. Nothing to click through: it just shows them. Works on your own Sim too. |

**Click your own Sim** → **Simulka AI** → **Memory & Notes…** to add or delete notes about your Sim, **Simulka AI** → **Notes** to read them in the top-right window, or **Simulka AI** → **Settings…** to change keys, change the language Sims speak, set how often thoughts come up by themselves and how long bubbles stay, or check the connection.

**Text a Sim by phone**

1. Open your Sim's **phone** and choose the app with the game's own chat options (usually the social one).
2. Pick **Simulka AI: Text a Sim…**, then choose who to write to. The list shows everyone your Sim knows, even if they aren't on this lot.
3. Type the message and click **Send**. Your message and the answer appear at the top right, with portraits. Click **Reply…** under the answer to write back.

**Good to know**

* Sims remember earlier conversations, separately for each pair of Sims and each save.
* Pick the language Sims speak in Settings → **Language Sims speak…**: **English** or **Русский (Russian)**. With Russian, the Simulka AI menus switch to Russian too.
* Your household's Sims also share a thought by themselves now and then (about every 15 minutes of play), only while the game is running, not when it's paused. Change it in Settings → **Thoughts by themselves…**: *Off*, *Sometimes* or *Often* (about every 6 minutes). Each thought is one AI reply from your daily free limit.
* Sometimes a reply comes with a gesture, like *(Mia wants to hug)*. For now it's only text.
* The free plan gives a few hundred replies a day and resets daily.
* When the Sims are on your lot, replies appear in speech bubbles above their heads, and thoughts in a cloud, for 7 seconds. Change it in Settings → **How long bubbles stay…** (5 to 30 seconds). Long replies are shortened in the bubble; the full text is in the top-right corner.
* Pets don't talk.

---

## Gemini doesn't work where you live {#no-gemini}

Google's Gemini isn't available in some countries, for example Russia and Belarus. Use one of these free options instead.

**Option 1: a free Z.ai key (recommended).** Z.ai is a Chinese AI company; its GLM Flash model is free.

1. Go to <https://z.ai/model-api> and sign up (email or Google account). No card needed.
2. Open <https://z.ai/manage-apikey/apikey-list>, click **Create a new API key**, type any name and copy the key.
3. In the game: click your Sim → **Simulka AI** → **Settings…** → **Z.ai key…** → paste → **Save**.
4. After a few seconds you should see **Z.ai: works**.

**Option 2: no key at all.** In the game: click your Sim → **Simulka AI** → **Settings…** → **Use the free server without a key**. You should see **OVHcloud: works**. This free server (OVHcloud, in Europe) answers only a few messages a minute, so wait a moment between messages. In Russia some internet providers slow down connections to European servers, so it may not work for everyone.

**Option 3: GigaChat by Sber (only for adult residents of Russia).** A Russian AI, so connections to it aren't slowed down in Russia. You need a Sber ID.

1. Go to <https://developers.sber.ru/studio/workspaces/my-space/get/gigachat-api> and sign in with your Sber ID.
2. Create a **GigaChat API** project as a private person. The free plan (*Freemium*) turns on by itself and lasts 12 months.
3. In the project open **Настройки API** (API settings), click **Получить ключ** (Get key) and copy the **Ключ авторизации** (authorization key) right away: it is shown only once. Don't copy the Client ID, that's something else.
4. In the game: click your Sim → **Simulka AI** → **Settings…** → **GigaChat key…** → paste → **Save**.
5. After a few seconds you should see **GigaChat: works**.

GigaChat refuses to talk about some topics; then you'll see a message about it.

You can turn on several options: Simulka AI tries Z.ai first, then GigaChat, then the free server.

---

## Optional: more free replies (Groq)

If you chat a lot and run out of Gemini's daily replies, Simulka AI can switch to Groq automatically.

1. Go to <https://console.groq.com/keys> and sign up (free).
2. Click **Create API Key**, type any name, click **Submit**, and **copy the key right away**. It starts with `gsk_` and is shown only once.
3. In the game: click your Sim → **Simulka AI** → **Settings…** → **Groq key…** → paste → **Save**.

---

## Optional: offline AI on your own computer (Ollama)

For a strong gaming PC (graphics card with 8 GB or more of video memory) or a Mac with an M1 or newer chip and 16 GB of memory. Simulka AI uses it only when the online AIs can't answer. The game can stutter for a moment while it thinks.

1. Install Ollama from <https://ollama.com/download>.
2. Open **Command Prompt** (Windows) or **Terminal** (Mac), type `ollama pull gemma4:e4b` and press Enter (it downloads several GB).
3. Nothing else to do: Simulka AI finds it by itself.

---

## Updating to a new version {#update}

The mod and your own data are kept in two different places:

| Where | What it is | When updating |
|---|---|---|
| **Mods** → **Simulka** | The mod itself (`Simulka.ts4script`, `Simulka_Menu.package` and `Simulka_UI.package`) | Replace them with the new ones |
| **The Sims 4** → **SimulkaData** | Your AI keys (`Simulka_Settings.txt`), what your Sims remember, your notes, the error log | **Never delete** |

**How to update:**

1. Quit the game.
2. Unzip the new `Simulka_v{{VERSION}}.zip`.
3. Copy the whole new `Simulka` folder, with all three files, into **Mods** and replace the old one (or delete the old `Simulka` folder first; that's fine, your keys and memories aren't in it).
4. Start the game. A message shows the new version. **Simulka AI** → **Settings…** always shows which version you have.

The mod is now called Simulka AI, but its folder is still called `Simulka`: keep that name.

---

## Problems and fixes

| What you see | What to do |
|---|---|
| No **Simulka AI** when you click a Sim | Check Steps 1 and 2, then restart the game. Load the household again after the restart. |
| The options aren't inside one **Simulka AI** group but show one by one, as **Simulka AI: Talk…** and so on | They work the same. To get the group, quit the game, copy the whole `Simulka` folder into **Mods** again (`Simulka_Menu.package` is missing) and start the game. |
| *"key looks wrong"* | Copy the key again from the website and enter it again in **Settings**. |
| Pasting doesn't work in the key box | Open `SimulkaData/Simulka_Settings.txt` in **Documents** → **Electronic Arts** → **The Sims 4** (it appears after the first game start) with Notepad (Mac: TextEdit), paste the key right after `gemini_key =`, and save. |
| *"free limit reached"* | Today's free replies are used up. Wait until tomorrow, or add a Groq key. |
| *"Gemini is overloaded right now"* | Google's servers are busy (HTTP 503); your key is fine. Simulka AI already retried and tried other Gemini models. Wait a minute and try again. A free Groq key (see above) lets Simulka AI switch automatically. |
| *"sent an empty answer several times"* | Simulka AI already asked again by itself. Try once more or say it differently. A free Groq key (see above) lets another AI answer instead. |
| *"isn't available from your internet connection"* | The free server can't be reached from your country or provider. Use a free Z.ai key instead (see above). |
| *"doesn't want to talk about this topic"* | GigaChat has its own list of forbidden topics. Say it differently, or add a Z.ai key: another AI may answer. |
| *"can't trust …"* or *"secure connection … failed"* | Check that your PC's date and time are correct, then try again. If it keeps happening, send `SimulkaData/errors.log` (in **Documents** → **Electronic Arts** → **The Sims 4**) to the mod author. |
| Anything else | Send `SimulkaData/errors.log` (in **Documents** → **Electronic Arts** → **The Sims 4**) to the mod author. |

**Privacy:** on free plans the AI companies (Google, Groq, Z.ai, Sber, OVHcloud) may use what you send to improve their products. Simulka AI sends only your Sims' names, traits and dialogue, so don't type real personal information into conversations.

**Coming from SimChatter?** Simulka AI is the new name of SimChatter.
1. Copy the `Simulka` folder into **Mods**. Leave the old `SimChatter` folder there for now.
2. Start the game and load a household. Simulka AI copies your keys and your Sims' memories from SimChatter and tells you so.
3. Quit the game, delete the `Mods/SimChatter` folder, and start the game again. Until you do, a message reminds you, because both mods would show their menus.

**To update to a new version,** see [Updating to a new version](#update).

**To remove the mod,** delete the `Mods/Simulka` folder. Your keys and your Sims' memories stay in `The Sims 4/SimulkaData`, in case you install it again; delete that folder too to remove them for good.
