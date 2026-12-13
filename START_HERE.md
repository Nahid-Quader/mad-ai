# Start here: open MAD AI in the AI coding assistant

This folder already contains a working first version of the MAD AI prototype plus the documents
the AI coding assistant needs to continue it. You do not need to write code yourself: you ask it in
plain words, and it does the work.

## What you need (one time)
1. **The AI coding assistant** installed on your computer. Your Pro plan includes it.
   Install guide: https://code.claude.com/docs/en/quickstart
2. **Python 3.11 or newer.** Check by typing `python --version` (or `python3 --version`) in a
   terminal. If it is missing, the AI coding assistant can help you install it.
3. **An Anthropic API key** for the app itself (separate from your Pro plan, billed per use):
   go to https://console.anthropic.com, sign up, add a small credit (for example $5 to $10),
   set a monthly spend limit, then create an API key under "API keys". Copy it somewhere safe.

## Steps
1. Unzip this pack into a new folder, for example `Documents/mad-ai`.
2. Open a terminal in that folder.
   - Windows: open the folder in File Explorer, click the address bar, type `cmd`, press Enter.
   - Mac: right-click the folder in Finder, choose "New Terminal at Folder".
3. Type `claude` and press Enter. The AI coding assistant starts and reads `CLAUDE.md` automatically.
4. Paste this as your first message:

> Read CLAUDE.md, START_HERE.md and the docs folder. I am not a programmer, so explain each step
> simply. First set up and run the MAD AI app on my computer in test mode (MOCK_AI=1) so I can see
> the screens in my browser. Then help me create the .env file with my Anthropic API key (I will
> paste the key myself into the file, do not ask me to paste it in this chat), and run it for real
> with the Smile3000 manual. Then show me how to open it on my phone on the same Wi-Fi.

5. Follow what the AI coding assistant says. When it asks permission to run a command, read the one-line
   description and allow it if it matches what you asked.

## Good next messages to the AI coding assistant
- "Let's do Milestone 3 in docs/BUILD_PLAN.md. I put the manual PDF for <brand model> in a folder."
- "The Bangla in the answers sounds too formal. Make it sound like a senior technician talking."
- "Help me put this code in a private GitHub repository."
- "Help me put the app online for free for the pilot (Milestone 5)."

## Important
- Keep the API key only in the `.env` file. Never paste it into chats, and do not type
  `export ANTHROPIC_API_KEY=...` in the terminal where the AI coding assistant runs (it would then
  bill your API account instead of using your Pro plan).
- This is a prototype. Technicians must follow their training and safety rules; the AI can be wrong.
