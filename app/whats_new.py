"""What an admin sees in the "What's new" window after logging in and after an update (Nahid, 28 Dec).

Every version (the name in the file VERSION) has its own list: only the major changes, in words a user understands, as
(icon, Bangla title, English title, Bangla text, English text). A new version needs a new list here; without one no window opens and
scripts/make_client_zip.py says so. Small fixes belong only in CHANGELOG.md.
"""

from . import config
from .i18n import t

# Always first, in every version: people copied the program folder by hand and lost the data.
COPY = ("💾", "অন্য কম্পিউটারে নিতে চান? হাতে কপি করবেন না", "Moving to another computer? Do not copy it by hand",
        "শুধু প্রোগ্রামের ফোল্ডার কপি করলে কেস, ছবি ও অ্যাকাউন্ট সাথে যায় না। যে ল্যাপটপে MAD AI চলে, তার নীল পাতায় “💾 MAD AI কপি করুন” বোতামটি চাপুন।",
        "Copying only the program folder leaves the cases, photos and accounts behind. On the laptop that runs MAD AI, press “💾 Copy MAD AI” on the blue page.")

CHANGES = {
    "1.0 Beta 1": [
        ("⚡", "অটো মোড", "Auto mode",
         "MAD AI সরাসরি সবচেয়ে সম্ভাব্য সমাধান দেয়, কাজ না হলে পরেরটি। ৩টিতে কাজ না হলে নিজেই ডায়াগনস্টিক মোডে যায়।",
         "MAD AI gives the most likely solution at once, then the next one. After 3 that did not work it goes on in Diagnostic mode by itself."),
        ("🔍", "ডায়াগনস্টিক মোড", "Diagnostic mode",
         "আগের ধাপে ধাপে পদ্ধতির নতুন নাম। কেসের মাঝেও নিচের ⚡ / 🔍 বোতাম দিয়ে মোড বদলানো যায়।",
         "The new name of the step-by-step way. The ⚡ / 🔍 button under the chat changes the mode, also in the middle of a case."),
        ("🧠", "সমাধান কাজ না হলে আরও ভালো খোঁজ", "A better search after a solution that did not work",
         "কোনো ধাপে “সমস্যা” চাপলে MAD AI আগে জানতে চায় কী দেখা গেছে। কিছু আটকে থাকলে আগে খোঁজে কোন অংশটি আটকাচ্ছে।",
         "When a step is marked “Problem”, MAD AI first asks what was seen. When something is stuck, it first finds out which part it is."),
        ("💾", "এক বোতামে পুরো MAD AI কপি", "Copy the whole MAD AI with one button",
         "সব কেস, ছবি, অ্যাকাউন্ট ও ম্যানুয়াল সহ USB ডিস্কে বা অন্য কম্পিউটারের জন্য।",
         "To a USB disk or for another computer, with all cases, photos, accounts and manuals."),
        ("🏷", "ভার্সন নম্বর", "Version number",
         "মেনু, লগইন পাতা ও নীল পাতায় ভার্সন দেখা যায়। নম্বর নতুন করে শুরু হয়েছে: 1.0 Beta 1 আগের 5.0-এর চেয়ে নতুন।",
         "Shown in the menu, on the login page and on the blue page. The numbers start again: 1.0 Beta 1 is newer than 5.0."),
    ],
}


def for_admin():
    """The window's content in the person's language."""
    item = lambda c: {"icon": c[0], "title": t(c[1], c[2]), "text": t(c[3], c[4])}
    changes = CHANGES.get(config.VERSION, [])
    return {"version": config.VERSION, "notice": item(COPY), "changes": [item(c) for c in changes]}
