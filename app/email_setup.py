"""Admin page /admin/email: enter the mail account MAD AI sends from, without touching .env.

The admin fills in the address and its app password; a test email to the admin decides. Only
settings that really sent it are saved, so a typing mistake never switches a working setup off.
"""

import smtplib

from fastapi import APIRouter, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse

from . import admin_ui, mailer
from .admin_ui import e as _e
from .accounts import check_admin, email_key, log, valid_email
from .i18n import t

router = APIRouter()
GMAIL = "smtp.gmail.com"


@router.get("/admin/email", response_class=HTMLResponse)
def email_page(me=Depends(check_admin)):
    return _show(me)


def _show(me, error="", ok="", address="", host="", port="587"):
    now = mailer.settings()
    if now:
        state = f"""<div class="card"><h3>{admin_ui.chip(t('চালু আছে', 'On'), 'good')} {t('ইমেইল চালু আছে', 'Email is on')}</h3>
<p class="meta">{t('পাঠানো হয় এই ঠিকানা থেকে', 'It is sent from')}</p><p><b>{_e(now['from'])}</b></p>
<p class="meta">{t('কেউ অনুমোদনের অপেক্ষায় থাকলে খবর যায় সব অ্যাডমিনের নিজের ইমেইলে।', 'When somebody waits for approval, every admin gets a note at their own email address.')}</p>
<div class="buttons">{admin_ui.button('/admin/email/test', t('পরীক্ষার ইমেইল পাঠান', 'Send a test email'), 'go')}
{admin_ui.button('/admin/email/remove', t('বন্ধ করুন', 'Switch off'), 'danger', t('ইমেইল পাঠানো বন্ধ করবেন?', 'Stop sending emails?'))}</div></div>"""
    else:
        state = admin_ui.note(t("ইমেইল এখনো চালু নেই। নতুন ইউজার কোনো লিংক পান না; আপনি নিজে অনুমোদন করেন।",
                                "Email is not set up yet. New users get no link; you approve them by hand."), "warn")
    link = lambda url, text: f'<br><a class="btn" href="{url}" target="_blank" rel="noopener">{text} ↗</a>'
    field = lambda label, small, attrs: f"<label>{label} <small>{small}</small><input {attrs}></label>"
    form = f"""<form method="post" action="/admin/email">
{field(t('Gmail ঠিকানা', 'Gmail address'), '', f'name="address" type="email" required maxlength="200" value="{_e(address)}" autocomplete="off" autocapitalize="none"')}
{field('App password', t('(১৬ অক্ষর)', '(16 letters)'), 'name="password" required maxlength="200" autocomplete="off" autocapitalize="none" spellcheck="false"')}
<details class="fold" {'open' if host else ''} style="margin-bottom:14px"><summary>{t('Gmail ছাড়া অন্য ইমেইল (কোম্পানির ইমেইল)', 'Another email account (company email)')}</summary>
<p class="meta">{t('এই দুটি তথ্য আপনার ইমেইল সেবাদাতার কাছে পাবেন। Gmail হলে খালি রাখুন।', 'Your email provider tells you these two. Leave them empty for Gmail.')}</p>
<div class="two">{field('SMTP server', '', f'name="host" placeholder="smtp.example.com" maxlength="200" value="{_e(host)}" autocapitalize="none"')}
{field('Port', '', f'name="port" inputmode="numeric" value="{_e(port)}" maxlength="5"')}</div></details>
<button class="go" data-wait="{_e(t('পাঠানো হচ্ছে…', 'Sending…'))}">{t('সংরক্ষণ করুন ও পরীক্ষার ইমেইল পাঠান', 'Save and send a test email')}</button></form>"""
    steps = [
        (t("Gmail অ্যাকাউন্ট", "The Gmail account"),
         t("আগের কোনো Gmail অ্যাকাউন্ট ব্যবহার করুন, অথবা MAD AI-এর জন্য নতুন একটি খুলুন (এটিই ভালো)। ইউজাররা এই ঠিকানা দেখবেন, তাই ব্যক্তিগতটি না দেওয়াই ভালো।",
           "Use a Gmail account you already have, or make a new one for MAD AI (better). Users see this address, so avoid a private one.")
         + link("https://accounts.google.com/signup", t("নতুন Gmail অ্যাকাউন্ট খুলুন", "Create a new Gmail account"))),
        ("2-Step Verification", t("ওই অ্যাকাউন্টে 2-Step Verification চালু করুন।", "Switch 2-Step Verification on in that account.")
         + link("https://myaccount.google.com/signinoptions/two-step-verification", t("2-Step Verification খুলুন", "Open 2-Step Verification"))),
        ("App password", t("নাম দিন MAD AI, তারপর <b>Create</b> চাপুন। Google ১৬ অক্ষরের একটি পাসওয়ার্ড দেখাবে, সেটি কপি করুন।",
                           "Type the name MAD AI and press <b>Create</b>. Google shows a password of 16 letters. Copy it.")
         + link("https://myaccount.google.com/apppasswords", t("App password খুলুন", "Open app passwords"))),
        (t("এখানে লিখুন", "Enter it here"), form),
    ]
    help_ = '<ol class="steps">' + "".join(f"<li><h3>{name}</h3>{text}</li>" for name, text in steps) + "</ol>"
    if now and not error:
        help_ = f'<details class="card fold"><summary><b>{t("অন্য অ্যাকাউন্ট ব্যবহার করুন", "Use another account")}</b></summary>{help_}</details>'
    else:
        help_ = f'<h2>{t("Gmail সেটআপ (একবার, প্রায় ৫ মিনিট)", "Gmail setup (once, about 5 minutes)")}</h2><div class="card">{help_}</div>'
    return admin_ui.page(t("ইমেইল সেটআপ", "Email setup"), (admin_ui.note(_e(error), "bad") if error else "")
                         + (admin_ui.note("✓ " + _e(ok), "good") if ok else "") + state + help_, "email", intro=t(
        "MAD AI এই ইমেইল থেকে পাঠায়: নতুন ইউজারের ইমেইল নিশ্চিত করার লিংক, ভুলে যাওয়া পাসওয়ার্ডের লিংক, অনুমোদনের খবর, আর কেউ অপেক্ষায় থাকলে অ্যাডমিনকে খবর।",
        "MAD AI sends from this account: the link that confirms a new email address, the link for a forgotten password, the news that an account was approved, and a note to admins when somebody is waiting."))


def _try(me, account=None):
    """Send the test email to the admin; returns what went wrong in plain words, or ""."""
    try:
        mailer.send(me["login"], t("MAD AI: পরীক্ষার ইমেইল", "MAD AI: test email"),
                    t("ইমেইল কাজ করছে। এখন থেকে MAD AI এই ঠিকানা থেকে ইমেইল পাঠাবে।",
                      "Email works. From now on MAD AI sends its emails from this address.") + "\n\nMAD AI", account)
        return ""
    except smtplib.SMTPAuthenticationError:
        return t("ঠিকানা বা app password ভুল। Gmail-এর সাধারণ পাসওয়ার্ড কাজ করে না, ১৬ অক্ষরের app password দিন।",
                 "The address or the app password is wrong. The normal Gmail password does not work here: use the app password of 16 letters.")
    except smtplib.SMTPException as e:
        print(f"email test: {type(e).__name__}: {e}")
        return t("ইমেইল সার্ভার ইমেইলটি নেয়নি: ", "The mail server did not take the email: ") + str(e)[:200]
    except (OSError, ValueError) as e:
        print(f"email test: {type(e).__name__}: {e}")
        return t("ইমেইল সার্ভারে সংযোগ হয়নি। ইন্টারনেট দেখুন; অন্য ইমেইল হলে server ও port দেখুন।",
                 "No connection to the mail server. Check the internet and, for another email account, the server and port.")


def _sent(me):
    return t(f"{me['login']} ঠিকানায় পরীক্ষার ইমেইল পাঠানো হয়েছে। ইনবক্স (ও Spam) দেখুন।",
             f"A test email was sent to {me['login']}. Look in your inbox (and spam folder).")


@router.post("/admin/email", response_class=HTMLResponse)
def email_save(address: str = Form(...), password: str = Form(...), host: str = Form(""), port: str = Form("587"),
               me=Depends(check_admin)):
    address, host = email_key(address), host.strip().lower()
    back = {"address": address, "host": host, "port": port}
    if not valid_email(address):
        return _show(me, t("সঠিক ইমেইল লিখুন।", "Enter a valid email address."), **back)
    if not port.strip().isdecimal() or not 0 < int(port) < 65536:
        return _show(me, t("Port একটি সংখ্যা, সাধারণত 587।", "The port is a number, usually 587."), **back)
    if host in ("", GMAIL):
        host, port, password = GMAIL, "587", "".join(password.split())  # Google shows it in groups of four
        if len(password) != 16:
            return _show(me, t("এটি app password নয়: app password ঠিক ১৬ অক্ষরের। Gmail-এর সাধারণ পাসওয়ার্ড দেবেন না।",
                               "This is not an app password: it has exactly 16 letters. Do not use the normal Gmail password."),
                         address=address)
    account = {"host": host, "port": int(port), "user": address, "password": password, "from": address}
    if error := _try(me, account):
        return _show(me, error, **back)
    mailer.save(account)
    log(me, "email set up", address)
    return _show(me, ok=_sent(me))


@router.post("/admin/email/test", response_class=HTMLResponse)
def email_test(me=Depends(check_admin)):
    error = _try(me)
    return _show(me, error) if error else _show(me, ok=_sent(me))


@router.post("/admin/email/remove")
def email_remove(me=Depends(check_admin)):
    mailer.save(None)
    log(me, "email switched off")
    return RedirectResponse("/admin/email", status_code=303)
