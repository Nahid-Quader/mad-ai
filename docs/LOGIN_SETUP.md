# Setting up emails and "Continue with ..." logins

Both are optional. Without them the app works as it is: people create an account with their email
address, and an admin approves it and gives a temporary password when somebody forgot theirs.
For the Google, Microsoft and Meta logins: after changing `.env`, close MAD AI and start it again.

`.env` holds passwords: never send it to anybody and never put it on GitHub.

## 1. Emails (free, about 5 minutes; no `.env` needed)
The client's admin does this in the app: **⋮ -> Admin -> Email setup**. The page shows the steps with links:
a Gmail account (an existing one or, better, a new one for MAD AI), 2-Step Verification, an "app password" of 16 letters. The admin enters the
address and the 16 letters; the app sends them a test email and saves the settings only when that worked.
It works at once, without a restart. Another email account (company email) needs its SMTP server and port.

The settings stay on that computer (`data/email_settings.json`), are never shown again and are not in the
data export. The `SMTP_...` lines in `.env` still work and are used only when nothing was entered on the page.

What changes: a new account must first open the link in the email, then it waits for the admin.
"Forgot password" sends a link. Admins get an email when somebody waits, users when they are approved.

## 2. Google
You need the permanent link of your MAD AI, for example `https://mad-ai.tail1a2b3.ts.net`. It must be
the permanent one (Tailscale), not a temporary Cloudflare link.
1. Open https://console.cloud.google.com and make a project called `MAD AI`.
2. Open **Google Auth Platform**, press **Get started**: app name `MAD AI`, your email, audience **External**.
3. **Clients** -> **Create client** -> type **Web application**. Under **Authorized redirect URIs** add your
   link with this ending: `https://mad-ai.tail1a2b3.ts.net/auth/google/callback`
4. Copy the client ID and the client secret into `.env` (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`).
5. **Audience**: while the app is in "Testing", only people on its test user list (at most 100) can use it.
   Add the employees there, or press **Publish app**.

## 3. Microsoft
1. Open https://entra.microsoft.com -> **App registrations** -> **New registration**. Name `MAD AI`; accounts:
   **any organizational directory and personal Microsoft accounts**; redirect URI: type **Web**,
   `https://mad-ai.tail1a2b3.ts.net/auth/microsoft/callback`
2. The **Application (client) ID** goes to `MICROSOFT_CLIENT_ID`.
3. **Certificates & secrets** -> **New client secret**: copy its **Value** to `MICROSOFT_CLIENT_SECRET`. It
   expires (at most 2 years): make a new one then.

## 4. Meta (Facebook)
Built, but for later: Meta shows it to the public only after the app is switched to Live, which needs a
privacy policy page and possibly a review. Values: `META_APP_ID`, `META_APP_SECRET`; return address
ending `/auth/meta/callback`.

## Good to know
- Each computer that runs MAD AI has its own link, so its return address must be added too.
- If the link changes (own domain later), change the return addresses.
- A Google login opens an existing account with the same email. Microsoft and Facebook do not confirm
  that an address belongs to the person, so they never open an existing account.
