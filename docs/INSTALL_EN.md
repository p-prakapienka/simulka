---
title: "Simulka AI {{VERSION}}: how to install"
lang: en
---

# Simulka AI: how to install

*Version {{VERSION}}*

Simulka AI lets your Sims really talk. You type what your Sim says, and the other Sim answers in their own personality, mood and relationship, and remembers what you talked about before.

It's **free**: it uses Google's free AI with your own free key. Setting it up takes about **5 minutes**, once.

> **Already have an older version?** Don't delete it! Go to [Updating to a new version](#update): deleting the old `Simulka` folder also deletes your keys and everything your Sims remember.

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
     └─ Simulka.ts4script
```

After the first game start, two more things appear in this folder: `Simulka_Settings.txt` (your keys) and the `SimulkaData` folder (your Sims' memories and notes). Never delete them; see [Updating to a new version](#update).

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
2. **Click your own Sim** → **Simulka AI: Settings…** → **Gemini key…**
3. Paste the key (**Ctrl+V**, Mac: **Cmd+V**) and click **Save**.
4. After a few seconds you should see **Gemini: works**. Done! 🎉

> Tip: if you click another Sim before entering a key, Simulka AI shows the same steps and a button to enter it.

---

## How to play

**Click another Sim** and pick from the menu:

| Menu option | What happens |
|---|---|
| **Simulka AI: Talk…** | Type what your Sim says (the box fits a few lines). The other Sim answers in a window with their portrait and mood. Click **Reply** to keep talking, or **Close**. Both lines also appear in the messages at the top right, so you can scroll back through the conversation. |
| **Simulka AI: Quick Chat…** | Pick *Tell a joke*, *Flirt*, *Compliment*, *Deep talk*, *Gossip*, *Comfort*, *Start an argument* or *Ask about their day*. The AI writes both lines. |
| **Simulka AI: Memory & Notes…** | Shows what the AI knows about that Sim. Add a note it always remembers about them (*"is secretly afraid of the dark"*), a note for the whole save (*"everyone in town is a vampire"*), delete notes, undo the last exchange, or make them forget the conversation. Works on your own Sim too. |

**Click your own Sim** → **Simulka AI: Memory & Notes…** for notes about your Sim, or **Simulka AI: Settings…** to change keys, change the language Sims speak, or check the connection.

**Good to know**

* Sims remember earlier conversations, separately for each pair of Sims and each save.
* Pick the language Sims speak in Settings → **Language Sims speak…**: **English** or **Русский (Russian)**. With Russian, the Simulka AI menus switch to Russian too.
* Sometimes a reply comes with a gesture, like *(Mia wants to hug)*. For now it's only text.
* The free plan gives a few hundred replies a day and resets daily.
* Pets don't talk.

---

## Gemini doesn't work where you live {#no-gemini}

Google's Gemini isn't available in some countries, for example Russia and Belarus. Use one of these free options instead.

**Option 1: a free Z.ai key (recommended).** Z.ai is a Chinese AI company; its GLM Flash model is free.

1. Go to <https://z.ai/model-api> and sign up (email or Google account). No card needed.
2. Open <https://z.ai/manage-apikey/apikey-list>, click **Create a new API key**, type any name and copy the key.
3. In the game: click your Sim → **Simulka AI: Settings…** → **Z.ai key…** → paste → **Save**.
4. After a few seconds you should see **Z.ai: works**.

**Option 2: no key at all.** In the game: click your Sim → **Simulka AI: Settings…** → **Use the free server without a key**. You should see **OVHcloud: works**. This free server (OVHcloud, in Europe) answers only a few messages a minute, so wait a moment between messages. In Russia some internet providers slow down connections to European servers, so it may not work for everyone.

You can use both: Simulka AI tries Z.ai first and the free server when Z.ai can't answer.

---

## Optional: more free replies (Groq)

If you chat a lot and run out of Gemini's daily replies, Simulka AI can switch to Groq automatically.

1. Go to <https://console.groq.com/keys> and sign up (free).
2. Click **Create API Key**, type any name, click **Submit**, and **copy the key right away**. It starts with `gsk_` and is shown only once.
3. In the game: click your Sim → **Simulka AI: Settings…** → **Groq key…** → paste → **Save**.

---

## Optional: offline AI on your own computer (Ollama)

For a strong gaming PC (graphics card with 8 GB or more of video memory) or a Mac with an M1 or newer chip and 16 GB of memory. Simulka AI uses it only when the online AIs can't answer. The game can stutter for a moment while it thinks.

1. Install Ollama from <https://ollama.com/download>.
2. Open **Command Prompt** (Windows) or **Terminal** (Mac), type `ollama pull gemma4:e4b` and press Enter (it downloads several GB).
3. Nothing else to do: Simulka AI finds it by itself.

---

## Updating to a new version {#update}

**Do not delete the old `Simulka` folder before installing a new version.** Besides the mod itself, it holds your own data, which the download doesn't have:

| In `Mods/Simulka` | What it is | On update |
|---|---|---|
| `Simulka.ts4script` | The mod itself | **Replace** with the new one |
| `Simulka_Settings.txt` | Your AI keys and the language Sims speak | **Never delete** |
| `SimulkaData` (folder) | What your Sims remember, your notes, the error log | **Never delete** |

If you delete the folder, you'll have to enter your keys again, and your Sims forget every conversation and note. Nothing can bring them back, except the Recycle Bin (Mac: Trash) if you haven't emptied it.

**How to update (Windows and Mac):**

1. Quit the game.
2. Unzip the new `Simulka_v{{VERSION}}.zip`.
3. Open the new `Simulka` folder you just unzipped and copy **only the file** `Simulka.ts4script`.
4. Open **Mods** → **Simulka** (your old folder) and paste it there.
   * **Windows:** choose **Replace the file in the destination**.
   * **Mac:** choose **Replace**.
5. Start the game. A message shows the new version. **Simulka AI: Settings…** always shows which version you have.

> **Mac:** don't drag the whole new `Simulka` folder onto the old one. The Finder then asks to **Replace** the whole folder, which deletes your keys and memories. Copy only the `Simulka.ts4script` file, as above.

> Want to be extra safe? Before updating, copy `Simulka_Settings.txt` and the `SimulkaData` folder to your Desktop. If something goes wrong, copy them back into `Mods/Simulka`.

The mod is now called Simulka AI, but its folder is still called `Simulka`: keep that name.

---

## Problems and fixes

| What you see | What to do |
|---|---|
| No **Simulka AI** options when you click a Sim | Check Steps 1 and 2, then restart the game. Load the household again after the restart. |
| *"key looks wrong"* | Copy the key again from the website and enter it again in **Settings**. |
| Pasting doesn't work in the key box | Open `Mods/Simulka/Simulka_Settings.txt` (it appears after the first game start) with Notepad (Mac: TextEdit), paste the key right after `gemini_key =`, and save. |
| *"free limit reached"* | Today's free replies are used up. Wait until tomorrow, or add a Groq key. |
| *"Gemini is overloaded right now"* | Google's servers are busy (HTTP 503); your key is fine. Simulka AI already retried and tried other Gemini models. Wait a minute and try again. A free Groq key (see above) lets Simulka AI switch automatically. |
| *"isn't available from your internet connection"* | The free server can't be reached from your country or provider. Use a free Z.ai key instead (see above). |
| *"can't trust …"* or *"secure connection … failed"* | Check that your PC's date and time are correct, then try again. If it keeps happening, send `Mods/Simulka/SimulkaData/errors.log` to the mod author. |
| Keys and Sims' memories are gone after an update | The old `Simulka` folder was deleted or replaced. Look in the Recycle Bin (Mac: Trash) for `Simulka_Settings.txt` and `SimulkaData`, restore them, and copy them back into `Mods/Simulka`. Next time, see [Updating to a new version](#update). |
| Anything else | Send `Mods/Simulka/SimulkaData/errors.log` to the mod author. |

**Privacy:** on free plans the AI companies (Google, Groq, Z.ai, OVHcloud) may use what you send to improve their products. Simulka AI sends only your Sims' names, traits and dialogue, so don't type real personal information into conversations.

**Coming from SimChatter?** Simulka AI is the new name of SimChatter.
1. Copy the `Simulka` folder into **Mods**. Leave the old `SimChatter` folder there for now.
2. Start the game and load a household. Simulka AI copies your keys and your Sims' memories from SimChatter and tells you so.
3. Quit the game, delete the `Mods/SimChatter` folder, and start the game again. Until you do, a message reminds you, because both mods would show their menus.

**To update to a new version,** see [Updating to a new version](#update). Don't delete the old folder.

**To remove the mod for good,** delete the `Mods/Simulka` folder. This also deletes your keys and your Sims' memories.
