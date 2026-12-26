import calendar
import asyncio
import base64
import hashlib
from html import escape
import logging
import os
import secrets
import sqlite3
import time
import string
import re
from urllib.parse import quote
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from telegram import CopyTextButton, InlineKeyboardButton as _TelegramInlineKeyboardButton, InlineKeyboardMarkup as _TelegramInlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup, Update
from telegram.ext import Application, ApplicationHandlerStop, CallbackQueryHandler, ChatMemberHandler, CommandHandler, ContextTypes, MessageHandler, TypeHandler, filters
import httpx

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
DB_PATH = os.getenv("DATABASE_PATH", "data.sqlite3")
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("sm-gmail-farmer")
# httpx INFO logs include full Telegram API URLs, which contain the bot token.
# Keep request URLs out of Render logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# Keep the text-to-command alias map used by the message handler.
_BUTTON_ORIGINAL_TEXT = {}

# Apply one consistent background-colour sequence to every bot keyboard.
# Telegram styles: danger=red, success=green, primary=blue.
_BUTTON_STYLE_SEQUENCE = ("danger", "success", "primary", "danger", "primary")
_inline_style_index = 0

def InlineKeyboardButton(*args, **kwargs):
    """Create inline buttons using the same repeating colour sequence."""
    global _inline_style_index
    kwargs.setdefault("style", _BUTTON_STYLE_SEQUENCE[_inline_style_index % len(_BUTTON_STYLE_SEQUENCE)])
    _inline_style_index += 1
    return _TelegramInlineKeyboardButton(*args, **kwargs)


def InlineKeyboardMarkup(*args, **kwargs):
    """Start the colour sequence again for each inline keyboard."""
    global _inline_style_index
    markup = _TelegramInlineKeyboardMarkup(*args, **kwargs)
    _inline_style_index = 0
    return markup


def make_reply_keyboard(rows, **kwargs):
    """Apply the repeating red, green, blue, red, blue sequence to every reply-menu button."""
    kwargs.pop("resize_keyboard", None)
    kwargs.setdefault("is_persistent", True)
    kwargs.setdefault("one_time_keyboard", False)
    plain_rows = []
    next_style_index = 0
    for row in rows:
        plain_row = []
        for item in row:
            original = item.text if isinstance(item, KeyboardButton) else str(item)
            style = _BUTTON_STYLE_SEQUENCE[next_style_index % len(_BUTTON_STYLE_SEQUENCE)]
            next_style_index += 1
            plain_row.append(KeyboardButton(text=original, style=style))
        plain_rows.append(plain_row)
    return ReplyKeyboardMarkup(plain_rows, resize_keyboard=True, **kwargs)

MENU_LABELS = {
    "bn": {"BOT UPDATE":"🔄 বট আপডেট", "CLAIM TASK":"💸 Claim Task ▸", "CREATE MAIL":"✉️ মেইল তৈরি", "TASKS":"📋 কাজসমূহ", "PROFILE":"🥷 প্রোফাইল", "WALLET":"💰 ব্যালেন্স", "REFERRAL":"👨‍👩‍👧‍👦 রেফার", "SUPPORT":"☎️ সাপোর্ট", "GIFT CARD":"🎁 গিফট কার্ড", "WITHDRAW":"🏦 উত্তোলন", "LANGUAGE":"🌐 ভাষা", "ADMIN PANEL":"🛠️ অ্যাডমিন প্যানেল", "CREATE GIFT":"🎁 গিফট তৈরি", "CREATE FACEBOOK ACCOUNT":"📘 ফেসবুক প্রোফাইল তৈরি"},
    "en": {"BOT UPDATE":"🔄 BOT UPDATE", "CLAIM TASK":"💸 Claim Task ▸", "CREATE MAIL":"✉️ CREATE MAIL", "TASKS":"📋 TASKS", "PROFILE":"🥷 PROFILE", "WALLET":"💰 BALANCE", "REFERRAL":"👨‍👩‍👧‍👦 REFERRAL", "SUPPORT":"☎️ SUPPORT", "GIFT CARD":"🎁 GIFT CARD", "WITHDRAW":"🏦 WITHDRAW", "LANGUAGE":"🌐 LANGUAGE", "ADMIN PANEL":"🛠️ ADMIN PANEL", "CREATE GIFT":"🎁 CREATE GIFT", "CREATE FACEBOOK ACCOUNT":"📘 CREATE FACEBOOK ACCOUNT"},
    "hi": {"BOT UPDATE":"🔄 बॉट अपडेट", "CLAIM TASK":"💸 Claim Task ▸", "CREATE MAIL":"✉️ मेल बनाएँ", "TASKS":"📋 कार्य", "PROFILE":"🥷 प्रोफ़ाइल", "WALLET":"💰 बैलेंस", "REFERRAL":"👨‍👩‍👧‍👦 रेफरल", "SUPPORT":"☎️ सहायता", "GIFT CARD":"🎁 गिफ्ट कार्ड", "WITHDRAW":"🏦 निकासी", "LANGUAGE":"🌐 भाषा", "ADMIN PANEL":"🛠️ एडमिन पैनल", "CREATE GIFT":"🎁 गिफ्ट बनाएँ", "CREATE FACEBOOK ACCOUNT":"📘 फेसबुक प्रोफ़ाइल बनाएँ"},
    "ur": {"BOT UPDATE":"🔄 بوٹ اپ ڈیٹ", "CLAIM TASK":"💸 Claim Task ▸", "CREATE MAIL":"✉️ میل بنائیں", "TASKS":"📋 کام", "PROFILE":"🥷 پروفائل", "WALLET":"💰 بیلنس", "REFERRAL":"👨‍👩‍👧‍👦 ریفرل", "SUPPORT":"☎️ مدد", "GIFT CARD":"🎁 گفٹ کارڈ", "WITHDRAW":"🏦 نکلوائیں", "LANGUAGE":"🌐 زبان", "ADMIN PANEL":"🛠️ ایڈمن پینل", "CREATE GIFT":"🎁 گفٹ بنائیں", "CREATE FACEBOOK ACCOUNT":"📘 فیس بک پروفائل بنائیں"},
    "ar": {"BOT UPDATE":"🔄 تحديث البوت", "CLAIM TASK":"💸 Claim Task ▸", "CREATE MAIL":"✉️ إنشاء ملف", "TASKS":"📋 المهام", "PROFILE":"🥷 الملف الشخصي", "WALLET":"💰 الرصيد", "REFERRAL":"👨‍👩‍👧‍👦 الإحالة", "SUPPORT":"☎️ الدعم", "GIFT CARD":"🎁 بطاقة هدية", "WITHDRAW":"🏦 سحب", "LANGUAGE":"🌐 اللغة", "ADMIN PANEL":"🛠️ لوحة الإدارة", "CREATE GIFT":"🎁 إنشاء هدية", "CREATE FACEBOOK ACCOUNT":"📘 إنشاء ملف فيسبوك"}
}
BOT_TEXT_DEFAULTS = {
    "welcome": "Welcome to SM GMAIL FARMER BOT.\nNEW MAIL price: {new_mail_price}",
    "create_mail_prompt": "Choose a profile category:",
    "old_mail": "📂 OLD MAIL\\n\\nOLD MAIL TASK IS CURRENTLY CLOSED. Old Mail work is not available in this bot at the moment.\\n\\nIf you want to sell old mail, please contact the Admin: @akifahmmed12_2_0",
    "my_accounts_empty": "📚 MY ALL ACCOUNT\n\nNo account records yet. Create a sample profile from NEW MAIL and submit it to see it here.",
    "new_mail_preview": "📋 PROFILE PREVIEW\n\nName: {display}\nProfile code: {profile_code}\nPassword: {demo_password}\nFictional DOB: {dob}\nReward: {reward}\n\n⚠️ FICTIONAL PROFILE ONLY — NOT A REAL GMAIL ACCOUNT.",
    "new_mail_submitted": "Profile submitted.\nRequest: #{profile_id}\nProfile name: {display}\nPassword: {demo_password}\nFictional profile only — no real Gmail account is created.\nReward: {reward}\nStatus: Pending review.",
    "facebook_entry": "FACEBOOK TASKS\nChoose an option. This feature accepts fictional sample text only; no real Facebook account, cookie, or session is used.",
    "facebook_two_factor": "TWO-FACTOR SYSTEM is currently unavailable. No real Facebook security settings are changed.",
    "facebook_uid_prompt": "Please send a UID using numbers or letters, for example: 556644 or dhff6gy74. Do not send passwords, cookies, or login tokens.",
    "facebook_uid_saved": "Sample UID saved. Press SUBMIT to continue.",
    "facebook_uid_invalid": "Please enter a UID using numbers or letters, for example: 556644 or dhff6gy74.",
    "facebook_code_prompt": "Enter sample text (maximum 500 words). Do not enter real cookies, session tokens, passwords, or login data.",
    "facebook_code_saved": "Sample text saved. Press SUBMIT to send the request to Admin.",
    "facebook_code_invalid": "Enter sample text of up to 500 words, then press SUBMIT. Real cookies, session tokens, passwords, and login data are not accepted.",
    "facebook_submitted": "Facebook request #{request_id} submitted to Admin.\nReward: {reward}\nStatus: Pending review.\nSample text only — not real login cookies."
}
BOT_TEXT_TRANSLATIONS = {
    "bn": {
        "new_mail_preview": "📋 প্রোফাইল প্রিভিউ\\n\\nনাম: {display}\\nপ্রোফাইল কোড: {profile_code}\\nনমুনা পাসওয়ার্ড: {demo_password}\\nজন্মতারিখ (কাল্পনিক): {dob}\\nপুরস্কার: {reward}\\nইমেইল: তৈরি করা হয়নি (শুধু নমুনা)\\n\\n⚠️ শুধুমাত্র নমুনা প্রোফাইল — এটি আসল Gmail অ্যাকাউন্ট নয়।"
    },
    "en": {
        "new_mail_preview": "📋 PROFILE PREVIEW\\n\\nName: {display}\\nProfile code: {profile_code}\\nPassword: {demo_password}\\nFictional birthday: {dob}\nReward: {reward}\\nEmail: Not created\\n\\n⚠️ SAMPLE PROFILE ONLY — NOT A REAL GMAIL ACCOUNT."
    },
    "hi": {
        "new_mail_preview": "📋 प्रोफ़ाइल पूर्वावलोकन\\n\\nनाम: {display}\\nप्रोफ़ाइल कोड: {profile_code}\\nनमूना पासवर्ड: {demo_password}\\nकाल्पनिक जन्मतिथि: {dob}\\nइनाम: {reward}\\nईमेल: नहीं बनाया गया (केवल नमूना)\\n\\n⚠️ केवल काल्पनिक डेमो प्रोफ़ाइल — यह वास्तविक Gmail खाता नहीं है।"
    },
    "ur": {
        "new_mail_preview": "📋 پروفائل کا پیش منظر\\n\\nنام: {display}\\nپروفائل کوڈ: {profile_code}\\nنمونہ پاس ورڈ: {demo_password}\\nفرضی تاریخِ پیدائش: {dob}\\nانعام: {reward}\\nای میل: نہیں بنائی گئی (صرف نمونہ)\\n\\n⚠️ صرف فرضی ڈیمو پروفائل — یہ حقیقی Gmail اکاؤنٹ نہیں ہے۔"
    },
    "ar": {
        "new_mail_preview": "📋 معاينة الملف الشخصي\\n\\nالاسم: {display}\\nرمز الملف الشخصي: {profile_code}\\nكلمة مرور نموذجية: {demo_password}\\nتاريخ ميلاد افتراضي: {dob}\\nالمكافأة: {reward}\\nالبريد الإلكتروني: لم يتم إنشاؤه (للتجربة فقط)\\n\\n⚠️ ملف نموذجي فقط — ليس حساب Gmail حقيقياً."
    }
}
BOT_TEXT_LABELS = {
    "welcome":"Welcome message (/start)", "create_mail_prompt":"Create Mail prompt",
    "old_mail":"Old Mail message", "my_accounts_empty":"My All Account empty message",
    "new_mail_preview":"New Mail preview / auto fields",
    "new_mail_submitted":"New Mail submit confirmation", "facebook_entry":"Facebook menu message",
    "facebook_two_factor":"Facebook 2FA message", "facebook_uid_prompt":"Facebook UID prompt",
    "facebook_uid_saved":"Facebook UID saved message", "facebook_uid_invalid":"Facebook UID invalid message",
    "facebook_code_prompt":"Facebook sample text prompt", "facebook_code_saved":"Facebook sample text saved message",
    "facebook_code_invalid":"Facebook sample text invalid message", "facebook_submitted":"Facebook pending confirmation"
}
def bot_text(key, language="bn", **values):
    # New Mail and Facebook task flows always use English, regardless of the
    # member's general language preference. Other bot sections stay localized.
    english_only_keys = {
        "create_mail_prompt", "old_mail", "my_accounts_empty",
        "new_mail_preview", "new_mail_submitted",
        "facebook_entry", "facebook_two_factor", "facebook_uid_prompt",
        "facebook_uid_saved", "facebook_uid_invalid", "facebook_code_prompt",
        "facebook_code_saved", "facebook_code_invalid", "facebook_submitted",
    }
    if key in english_only_keys:
        language = "en"
    with db() as con:
        row = con.execute("SELECT text FROM bot_texts WHERE language=? AND text_key=?", (language, key)).fetchone()
    template = row["text"] if row else BOT_TEXT_TRANSLATIONS.get(language, {}).get(key, BOT_TEXT_DEFAULTS[key])
    if key == "new_mail_preview":
        # Old/incomplete language overrides must not hide any fields in the full preview.
        try:
            required_preview_fields = {"display", "profile_code", "demo_password", "dob", "reward"}
            saved_fields = {field for _, field, _, _ in string.Formatter().parse(template) if field}
        except ValueError:
            saved_fields = set()
        if not required_preview_fields.issubset(saved_fields):
            template = BOT_TEXT_TRANSLATIONS.get(language, {}).get(key, BOT_TEXT_DEFAULTS[key])
    if not row and key == "welcome" and language in LANGUAGE_TEXT:
        template = LANGUAGE_TEXT[language]["welcome"] + "\nNEW MAIL price: {new_mail_price}"
    allowed = {"new_mail_price","display","demo_password","profile_code","dob","reward","profile_id","request_id"}
    safe_values = {k:v for k,v in values.items() if k in allowed}
    try:
        return template.format_map({k:safe_values.get(k, "") for k in allowed})
    except (ValueError, KeyError):
        return template

def menu_label(canonical, language):
    default = MENU_LABELS.get(language, MENU_LABELS["bn"]).get(canonical, canonical)
    with db() as con:
        row = con.execute("SELECT label FROM bot_menu_labels WHERE language=? AND menu_key=?", (language, canonical)).fetchone()
    return row["label"] if row and row["label"] else default

def complete_task_menu(user_id):
    # Keep this task submenu in English and show the three requested actions in order.
    return make_reply_keyboard([
        ["✉️ CREATE MAIL"],
        ["📘 CREATE FACEBOOK ACCOUNT"],
        ["📋 OTHER TASK"],
        ["🔙 BACK"]
    ])

def main_menu(user_id):
    lang = user_language(user_id)
    rows = [
        [menu_label("CLAIM TASK", lang)],
        [menu_label("PROFILE", lang), menu_label("WALLET", lang)],
        [menu_label("REFERRAL", lang), menu_label("WITHDRAW", lang)],
        [menu_label("SUPPORT", lang), menu_label("GIFT CARD", lang)],
        [menu_label("LANGUAGE", lang)],
        [menu_label("ADMIN PANEL", lang)] if is_admin(user_id) else []
    ]
    return make_reply_keyboard(rows)

def canonical_menu_message(message, language):
    # Normalize all supported Create Mail submenu captions across languages.
    # Telegram sends the exact visible caption, including its emoji, so accept
    # both current labels and older/plain-text variants before routing.
    raw = (message or "").strip()
    compact = " ".join(raw.split())
    profile_aliases = {
        "🆕 NEW MAIL": "NEW MAIL",
        "📧 NEW MAIL": "NEW MAIL",
        "NEW MAIL": "NEW MAIL",
        "📧 নতুন মেইল": "NEW MAIL",
        "নতুন মেইল": "NEW MAIL",
        "🗓️ 7 DAYS REPORT": "7 DAYS REPORT",
        "🗓️ ৭ দিনের রিপোর্ট": "7 DAYS REPORT",
        "৭ দিনের রিপোর্ট": "7 DAYS REPORT",
        "7 DAYS REPORT": "7 DAYS REPORT",
        "🗓️ 7 दिन की रिपोर्ट": "7 DAYS REPORT",
        "🗓️ 7 دن کی رپورٹ": "7 DAYS REPORT",
        "🗓️ تقرير 7 أيام": "7 DAYS REPORT",
    }
    if compact in profile_aliases:
        return profile_aliases[compact]
    # Aliases for the renamed buttons in the Claim Task submenu.
    if compact in ("✉️ CREATE MAIL", "CREATE MAIL"):
        return "CREATE MAIL"
    if compact in ("📘 CREATE FACEBOOK ACCOUNT", "CREATE FACEBOOK ACCOUNT"):
        return "CREATE FACEBOOK ACCOUNT"
    if compact in ("📋 OTHER TASK", "OTHER TASK"):
        return "TASKS"
    for canonical in MENU_LABELS.get(language, MENU_LABELS["en"]):
        if compact == menu_label(canonical, language) or compact == MENU_LABELS.get(language, MENU_LABELS["en"])[canonical]:
            return canonical
    for key, label in SUBMENU_LABELS.get(language, SUBMENU_LABELS["en"]).items():
        if compact == label:
            return "BACK" if key == "BACK" else key
    return compact

LANGUAGE_MENU = make_reply_keyboard(
    [["🇧🇩 বাংলা", "🇬🇧 English"], ["🇮🇳 हिन्दी", "🇵🇰 اردو"], ["🇸🇦 العربية"], ["🔙 BACK"]],
    resize_keyboard=True
)
LANGUAGE_CODES = {"🇧🇩 বাংলা":"bn","🇬🇧 English":"en","🇮🇳 हिन्दी":"hi","🇵🇰 اردو":"ur","🇸🇦 العربية":"ar"}
LANGUAGE_TEXT = {
"bn":{"choose":"🌐 আপনার পছন্দের ভাষা নির্বাচন করুন:","saved":"✅ আপনার ভাষা সংরক্ষণ করা হয়েছে।","join":"বট ব্যবহার করার আগে আমাদের Telegram চ্যানেলে যোগ দিন।\nযোগ দেওয়ার পর নিচের যাচাই বাটনে চাপ দিন।","verified":"ধন্যবাদ! আপনার চ্যানেল সদস্যতা যাচাই করা হয়েছে।","not_joined":"আপনি এখনো চ্যানেলে যোগ দেননি। আগে যোগ দিন, তারপর আবার যাচাই করুন।","welcome":"SM GMAIL FARMER BOT-এ স্বাগতম।"},
"en":{"choose":"Please choose your preferred language:","saved":"✅ Your language preference has been saved.","join":"Please join our Telegram channel before using the bot.\nAfter joining, press the verification button below.","verified":"Thank you! Your channel membership has been verified.","not_joined":"You have not joined the channel yet. Join first, then verify again.","welcome":"Welcome to SM GMAIL FARMER BOT."},
"hi":{"choose":"कृपया अपनी पसंदीदा भाषा चुनें:","saved":"✅ आपकी भाषा सुरक्षित कर दी गई है।","join":"बॉट इस्तेमाल करने से पहले हमारे Telegram चैनल से जुड़ें।\nजुड़ने के बाद नीचे सत्यापन बटन दबाएँ।","verified":"धन्यवाद! चैनल सदस्यता सत्यापित हो गई है।","not_joined":"आप अभी चैनल से नहीं जुड़े हैं। पहले जुड़ें, फिर दोबारा जाँचें।","welcome":"SM GMAIL FARMER BOT में आपका स्वागत है।"},
"ur":{"choose":"براہِ کرم اپنی پسندیدہ زبان منتخب کریں:","saved":"✅ آپ کی زبان محفوظ کر دی گئی ہے۔","join":"بوٹ استعمال کرنے سے پہلے ہمارے Telegram چینل میں شامل ہوں۔\nشامل ہونے کے بعد نیچے تصدیق کا بٹن دبائیں۔","verified":"شکریہ! چینل کی رکنیت کی تصدیق ہو گئی ہے۔","not_joined":"آپ ابھی چینل میں شامل نہیں ہوئے۔ پہلے شامل ہوں، پھر دوبارہ تصدیق کریں۔","welcome":"SM GMAIL FARMER BOT میں خوش آمدید۔"},
"ar":{"choose":"يرجى اختيار لغتك المفضلة:","saved":"✅ تم حفظ تفضيل اللغة.","join":"يرجى الانضمام إلى قناة Telegram قبل استخدام البوت.\nبعد الانضمام، اضغط زر التحقق أدناه.","verified":"شكراً! تم التحقق من اشتراكك في القناة.","not_joined":"لم تنضم إلى القناة بعد. انضم أولاً ثم أعد التحقق.","welcome":"مرحباً بك في SM GMAIL FARMER BOT."}
}
SUBMENU_LABELS = {
    "bn": {"OLD MAIL":"📂 পুরোনো মেইল","NEW MAIL":"📧 নতুন মেইল","7 DAYS REPORT":"🗓️ ৭ দিনের রিপোর্ট","MY ALL ACCOUNT":"📚 আমার সব অ্যাকাউন্ট","BACK":"⬅️ ফিরে যান","CHANGE CURRENCY":"🌍 মুদ্রা পরিবর্তন"},
    "en": {"OLD MAIL":"📂 OLD MAIL","NEW MAIL":"📧 NEW MAIL","7 DAYS REPORT":"🗓️ 7 DAYS REPORT","MY ALL ACCOUNT":"📚 MY ALL ACCOUNT","BACK":"🔙 BACK","CHANGE CURRENCY":"🌍 CHANGE CURRENCY"},
    "hi": {"OLD MAIL":"📂 पुराना मेल","NEW MAIL":"📧 नया मेल","7 DAYS REPORT":"🗓️ 7 दिन की रिपोर्ट","MY ALL ACCOUNT":"📚 मेरे सभी खाते","BACK":"⬅️ वापस","CHANGE CURRENCY":"🌍 मुद्रा बदलें"},
    "ur": {"OLD MAIL":"📂 پرانی میل","NEW MAIL":"📧 نئی میل","7 DAYS REPORT":"🗓️ 7 دن کی رپورٹ","MY ALL ACCOUNT":"📚 میرے تمام اکاؤنٹس","BACK":"⬅️ واپس","CHANGE CURRENCY":"🌍 کرنسی تبدیل کریں"},
    "ar": {"OLD MAIL":"📂 البريد القديم","NEW MAIL":"📧 بريد جديد","7 DAYS REPORT":"🗓️ تقرير 7 أيام","MY ALL ACCOUNT":"📚 كل حساباتي","BACK":"⬅️ رجوع","CHANGE CURRENCY":"🌍 تغيير العملة"}
}
def user_language(user_id):
    with db() as con:
        row=con.execute("SELECT language FROM users WHERE user_id=?",(user_id,)).fetchone()
    lang = row["language"] if row and row["language"] in LANGUAGE_TEXT else "en"
    return lang

def language_text(user_id,key):
    return LANGUAGE_TEXT[user_language(user_id)][key]


TASK_UI_TEXT = {
"bn":{"new":"নতুন কাজ #{id} পাওয়া যাচ্ছে।\\nপুরস্কার: {reward}\\nনির্দেশনা দেখতে TASKS খুলুন।","none":"এই মুহূর্তে কোনো সক্রিয় কাজ নেই।","slots":"কাজ #{id} — পুরস্কার {reward} — বাকি স্লট: {slots}","not_found":"কাজটি পাওয়া যায়নি অথবা আর সক্রিয় নেই।","full":"এই কাজের সব স্লট পূর্ণ হয়েছে।","unavailable":"এই কাজটি এখন পাওয়া যাচ্ছে না অথবা সব স্লট পূর্ণ।","already":"আপনি এই কাজটি ইতিমধ্যে নিয়েছেন বা জমা দিয়েছেন।","claimed":"কাজটি নেওয়া হয়েছে। নির্দেশনা সম্পন্ন করে স্ক্রিনশট/ছবি বা প্রমাণের ভিডিও পাঠান। এরপর SEND TO ADMIN চাপুন।","proof_first":"আগে আপনার স্ক্রিনশট প্রমাণ পাঠান।","proof_sent":"প্রমাণ অ্যাডমিনের কাছে পাঠানো হয়েছে। সাবমিশন #{id} যাচাইয়ের অপেক্ষায় আছে।","reference":"কাজ #{id}-এর রেফারেন্স","reward":"পুরস্কার","remaining":"বাকি স্লট"},
"en":{"new":"New task #{id} is available.\nReward: {reward}\\nOpen TASKS to view instructions.","none":"No active tasks right now.","slots":"Task #{id} — Reward {reward} — Slots remaining: {slots}","not_found":"Task not found or inactive.","full":"All slots for this task are filled.","unavailable":"This task is unavailable or all slots are filled.","already":"You have already claimed or submitted this task.","claimed":"Task claimed. Complete the instructions, then send a screenshot/photo or proof video here. After sending it, press SEND TO ADMIN.","proof_first":"Please send your screenshot proof first.","proof_sent":"Proof sent to Admin. Submission #{id} is pending review.","reference":"Task #{id} reference","reward":"Reward","remaining":"Slots remaining"},
"hi":{"new":"नया कार्य #{id} उपलब्ध है।\\nइनाम: {reward}\\nनिर्देश देखने के लिए TASKS खोलें।","none":"अभी कोई सक्रिय कार्य उपलब्ध नहीं है।","slots":"कार्य #{id} — इनाम {reward} — शेष स्लॉट: {slots}","not_found":"कार्य नहीं मिला या निष्क्रिय है।","full":"इस कार्य के सभी स्लॉट भर चुके हैं।","unavailable":"यह कार्य उपलब्ध नहीं है या सभी स्लॉट भर चुके हैं।","already":"आप यह कार्य पहले ही ले चुके हैं या जमा कर चुके हैं।","claimed":"कार्य ले लिया गया है। निर्देश पूरे करें और स्क्रीनशॉट/फोटो या प्रमाण वीडियो भेजें। फिर SEND TO ADMIN दबाएँ।","proof_first":"कृपया पहले स्क्रीनशॉट प्रमाण भेजें।","proof_sent":"प्रमाण एडमिन को भेज दिया गया। सबमिशन #{id} समीक्षा के लिए लंबित है।","reference":"कार्य #{id} का संदर्भ","reward":"इनाम","remaining":"शेष स्लॉट"},
"ur":{"new":"نیا کام #{id} دستیاب ہے۔\\nانعام: {reward}\\nہدایات دیکھنے کے لیے TASKS کھولیں۔","none":"اس وقت کوئی فعال کام موجود نہیں۔","slots":"کام #{id} — انعام {reward} — باقی سلاٹس: {slots}","not_found":"کام نہیں ملا یا غیر فعال ہے۔","full":"اس کام کے تمام سلاٹس بھر چکے ہیں۔","unavailable":"یہ کام دستیاب نہیں یا تمام سلاٹس بھر چکے ہیں۔","already":"آپ یہ کام پہلے ہی لے چکے ہیں یا جمع کرا چکے ہیں۔","claimed":"کام لے لیا گیا ہے۔ ہدایات مکمل کریں، پھر اسکرین شاٹ/تصویر یا ثبوت کی ویڈیو بھیجیں۔ اس کے بعد SEND TO ADMIN دبائیں۔","proof_first":"براہِ کرم پہلے اسکرین شاٹ ثبوت بھیجیں۔","proof_sent":"ثبوت ایڈمن کو بھیج دیا گیا۔ درخواست نمبر #{id} زیرِ جائزہ ہے۔","reference":"کام #{id} کا حوالہ","reward":"انعام","remaining":"باقی سلاٹس"},
"ar":{"new":"مهمة جديدة رقم #{id} متاحة الآن.\\nالمكافأة: {reward}\\nافتح TASKS لعرض التعليمات.","none":"لا توجد مهام نشطة حالياً.","slots":"المهمة #{id} — المكافأة {reward} — الأماكن المتبقية: {slots}","not_found":"المهمة غير موجودة أو غير نشطة.","full":"اكتملت جميع الأماكن لهذه المهمة.","unavailable":"هذه المهمة غير متاحة أو اكتملت جميع الأماكن.","already":"لقد اخترت هذه المهمة أو أرسلتها بالفعل.","claimed":"تم اختيار المهمة. أكمل التعليمات ثم أرسل لقطة شاشة/صورة أو فيديو إثبات، وبعد ذلك اضغط SEND TO ADMIN.","proof_first":"يرجى إرسال لقطة إثبات الشاشة أولاً.","proof_sent":"تم إرسال الإثبات إلى المشرف. الطلب رقم #{id} قيد المراجعة.","reference":"مرجع المهمة #{id}","reward":"المكافأة","remaining":"الأماكن المتبقية"}
}

async def translate_task_details(task_id, source_text, language):
    language = language if language in LANGUAGE_TEXT else "en"
    if language == "en" or not source_text:
        return source_text
    with db() as con:
        cached = con.execute("SELECT translated_details FROM published_task_translations WHERE task_id=? AND language=?", (task_id, language)).fetchone()
    if cached:
        return cached["translated_details"]
    protected = []
    pattern = re.compile(r"https?://[^\s<>]+|www\.[^\s<>]+|@[A-Za-z0-9_]+|\$?\d+(?:[.,]\d+)?%?")
    def hold(match):
        protected.append(match.group(0))
        return f"ZXQKEEP{len(protected)-1}QXZ"
    marked = pattern.sub(hold, source_text)
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            response = await client.get("https://translate.googleapis.com/translate_a/single",
                params={"client":"gtx","sl":"auto","tl":language,"dt":"t","q":marked},
                headers={"User-Agent":"Mozilla/5.0"})
            response.raise_for_status()
            payload = response.json()
        translated = "".join(part[0] for part in payload[0] if part and part[0])
        for index, original in enumerate(protected):
            translated = translated.replace(f"ZXQKEEP{index}QXZ", original)
        if not translated.strip():
            return source_text
        with db() as con:
            con.execute("""INSERT INTO published_task_translations(task_id,language,translated_details)
                VALUES(?,?,?) ON CONFLICT(task_id,language) DO UPDATE SET
                translated_details=excluded.translated_details,updated_at=CURRENT_TIMESTAMP""",
                (task_id, language, translated))
        return translated
    except Exception:
        log.exception("Task translation failed for task %s / %s", task_id, language)
        return source_text


def task_ui(user_id, key, **values):
    language = user_language(user_id)
    return TASK_UI_TEXT.get(language, TASK_UI_TEXT["en"])[key].format(**values)

def submenu_label(key, language):
    return SUBMENU_LABELS.get(language, SUBMENU_LABELS["en"]).get(key, key)

def profile_menu(user_id):
    lang = user_language(user_id)
    return make_reply_keyboard([
        [submenu_label("OLD MAIL",lang), submenu_label("NEW MAIL",lang)],
        [submenu_label("7 DAYS REPORT",lang)],
        [submenu_label("MY ALL ACCOUNT",lang), submenu_label("BACK",lang)]
    ])

async def language_prompt(update):
    lang = user_language(update.effective_user.id)
    back = submenu_label("BACK", lang)
    keyboard = make_reply_keyboard([["🇧🇩 বাংলা", "🇬🇧 English"], ["🇮🇳 हिन्दी", "🇵🇰 اردو"], ["🇸🇦 العربية"], [back]])
    await reply_to_context(update.message, LANGUAGE_TEXT[lang]["choose"], reply_markup=keyboard)
PROFILE_MENU = make_reply_keyboard([["📂 OLD MAIL", "🆕 NEW MAIL"], ["🗓️ 7 DAYS REPORT"], ["📚 MY ALL ACCOUNT", "🔙 BACK"]], resize_keyboard=True)
ADMIN_MENU = make_reply_keyboard(
    [["📊 PENDING SUMMARY"],
     ["📧 PENDING GMAIL", "✅ APPROVE"],
     ["🧩 PENDING TASKS", "👥 MEMBERS"],
     ["📘 FACEBOOK ACCOUNT PENDING", "💵 FACEBOOK COOKIE PRICE"],
     ["💱 EDIT RATE"],
     ["🔑 SAMPLE PROFILE PASSWORD"],
     ["➕ ADD TASK", "📝 EDIT TASK"],
     ["🎁 CREATE GIFT", "🗑️ DELETE TASK"],
     ["💸 PENDING WITHDRAWAL", "💰 USER BALANCE"],
     ["💵 NEW MAIL PRICE", "🗓️ 7 DAYS REPORT PRICE"],
     ["📢 BROADCAST"],
     ["✏️ EDIT BOT", "⚙️ SETTINGS"],
     ["👥 REFERRAL SETTINGS"],
     ["🧰 JOB TRACKER"],
     ["🔙 BACK"]]
)
BACK = make_reply_keyboard([["🔙 BACK"]], resize_keyboard=True)

CHANNEL_USERNAME = "@sm_gmail_farmer_official"
CHANNEL_URL = "https://t.me/sm_gmail_farmer_official"
JOIN_GATE = InlineKeyboardMarkup([
    [InlineKeyboardButton("JOIN CHANNEL", url=CHANNEL_URL)],
    [InlineKeyboardButton("I HAVE JOINED — VERIFY", callback_data="channel_verify")],
])

BACKUP_WORKER_URL = os.getenv("BACKUP_WORKER_URL", "").strip().rstrip("/")
BACKUP_AUTH_TOKEN = os.getenv("BACKUP_AUTH_TOKEN", "").strip()
LAST_BACKUP_DATE = None
LAST_BACKUP_AT = 0.0

async def restore_backup_if_database_missing():
    """Restore the newest remote snapshot only when the local DB is absent/empty.
    The remote rolling backups are deleted only after SQLite integrity is verified
    and the restored file has been atomically installed.
    """
    path = Path(DB_PATH)
    if path.exists() and path.stat().st_size > 0:
        try:
            check = sqlite3.connect(str(path))
            integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
            check.close()
            if integrity == "ok":
                return False
            log.error("Local database integrity check failed: %s", integrity)
        except sqlite3.DatabaseError:
            log.exception("Local database is unreadable; attempting remote restore.")
    if not BACKUP_WORKER_URL or not BACKUP_AUTH_TOKEN:
        log.warning("Remote backup is not configured; starting without restore.")
        return False
    headers = {"Authorization": f"Bearer {BACKUP_AUTH_TOKEN}"}
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.get(f"{BACKUP_WORKER_URL}/latest", headers=headers)
        if response.status_code == 404:
            log.info("No remote snapshot exists yet.")
            return False
        response.raise_for_status()
        payload = response.json()
        raw = base64.b64decode(payload["data"], validate=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".restore.tmp")
        temp.write_bytes(raw)
        try:
            check = sqlite3.connect(str(temp))
            result = check.execute("PRAGMA integrity_check").fetchone()[0]
            check.close()
            if result != "ok":
                raise RuntimeError(f"Restored SQLite integrity check failed: {result}")
            os.replace(temp, path)
            ack = await client.post(
                f"{BACKUP_WORKER_URL}/restore-complete",
                headers=headers,
                json={"key": payload["key"]},
            )
            ack.raise_for_status()
            log.info("Restored and verified database from %s; remote snapshot preserved.", payload["key"])
            return True
        except Exception:
            if temp.exists():
                temp.unlink()
            raise

async def backup_database_if_due():
    global LAST_BACKUP_DATE, LAST_BACKUP_AT
    today = date.today().isoformat()
    # Render Free has an ephemeral filesystem. Persist every completed Telegram
    # update so wallet credits/debits are not lost behind a 5-minute backup window.
    if not BACKUP_WORKER_URL or not BACKUP_AUTH_TOKEN:
        log.warning("Remote backup is not configured; no backup was uploaded.")
        return
    path = Path(DB_PATH)
    if not path.exists() or path.stat().st_size == 0:
        return
    raw = path.read_bytes()
    encoded = base64.b64encode(raw).decode("ascii")
    headers = {"Authorization": f"Bearer {BACKUP_AUTH_TOKEN}"}
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            f"{BACKUP_WORKER_URL}/backup",
            headers=headers,
            json={"app": "gmail-farmer", "date": today, "data": encoded, "sha256": hashlib.sha256(raw).hexdigest()},
        )
        response.raise_for_status()
    LAST_BACKUP_DATE = today
    LAST_BACKUP_AT = time.monotonic()
    log.info("Updated persistent remote database snapshot for %s.", today)

async def _run_background_backup_queue(application):
    """Upload coalesced database snapshots without blocking Telegram updates."""
    try:
        while True:
            application.bot_data["_backup_pending"] = False
            # Keep snapshots frequent while avoiding one remote upload per tap.
            elapsed = time.monotonic() - LAST_BACKUP_AT if LAST_BACKUP_AT else 5.0
            if LAST_BACKUP_AT and elapsed < 5.0:
                await asyncio.sleep(5.0 - elapsed)
            await backup_database_if_due()
            if not application.bot_data.get("_backup_pending"):
                break
    except Exception:
        log.exception("Background database backup failed; local database was not changed.")
    finally:
        application.bot_data.pop("_backup_task", None)
        # A new update may have arrived while the previous snapshot was uploading.
        if application.bot_data.get("_backup_pending"):
            application.bot_data["_backup_task"] = application.create_task(
                _run_background_backup_queue(application),
                name="database-backup-queue",
            )


async def backup_after_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Queue a persistent snapshot and return immediately to the Telegram handler."""
    application = context.application
    application.bot_data["_backup_pending"] = True
    task = application.bot_data.get("_backup_task")
    if task is None or task.done():
        application.bot_data["_backup_task"] = application.create_task(
            _run_background_backup_queue(application),
            name="database-backup-queue",
        )

def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, username TEXT NOT NULL DEFAULT '',
            first_name TEXT NOT NULL DEFAULT '', balance_usd REAL NOT NULL DEFAULT 0,
            language TEXT NOT NULL DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        user_columns = {row["name"] for row in con.execute("PRAGMA table_info(users)").fetchall()}
        if "language" not in user_columns:
            con.execute("ALTER TABLE users ADD COLUMN language TEXT NOT NULL DEFAULT ''")
        if "currency_country" not in user_columns:
            con.execute("ALTER TABLE users ADD COLUMN currency_country TEXT NOT NULL DEFAULT 'Bangladesh'")
        if "currency_code" not in user_columns:
            con.execute("ALTER TABLE users ADD COLUMN currency_code TEXT NOT NULL DEFAULT 'BDT'")
        if "currency_symbol" not in user_columns:
            con.execute("ALTER TABLE users ADD COLUMN currency_symbol TEXT NOT NULL DEFAULT '৳'")
        con.execute("""CREATE TABLE IF NOT EXISTS profiles(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            profile_code TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
            profile_type TEXT NOT NULL, birth_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT, reviewed_by INTEGER)""")
        con.execute("""CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            details TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            reward_usd REAL NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT, reviewed_by INTEGER)""")
        con.execute("""CREATE TABLE IF NOT EXISTS withdrawals(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            method TEXT NOT NULL, network TEXT NOT NULL DEFAULT '',
            destination TEXT NOT NULL, amount_usd REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT, reviewed_by INTEGER,
            currency TEXT NOT NULL DEFAULT 'USDT', gross_amount REAL NOT NULL DEFAULT 0,
            fee_amount REAL NOT NULL DEFAULT 0, net_amount REAL NOT NULL DEFAULT 0)""")
        profile_columns = {row["name"] for row in con.execute("PRAGMA table_info(profiles)").fetchall()}
        for name, declaration in [("demo_email", "TEXT"), ("demo_password", "TEXT"), ("reward_usd", "REAL NOT NULL DEFAULT 0.17"), ("admin_reminded_at", "TEXT"), ("old_mail_age_days", "INTEGER NOT NULL DEFAULT 0"), ("old_mail_twofa_enabled", "INTEGER NOT NULL DEFAULT 0"), ("old_mail_demo_code", "TEXT"), ("old_mail_demo_screenshot_file_id", "TEXT"), ("old_mail_demo_screenshot_type", "TEXT")]:
            if name not in profile_columns:
                con.execute(f"ALTER TABLE profiles ADD COLUMN {name} {declaration}")
        existing = {row["name"] for row in con.execute("PRAGMA table_info(withdrawals)").fetchall()}
        for name, declaration in [
            ("currency", "TEXT NOT NULL DEFAULT 'USDT'"),
            ("gross_amount", "REAL NOT NULL DEFAULT 0"),
            ("fee_amount", "REAL NOT NULL DEFAULT 0"),
            ("net_amount", "REAL NOT NULL DEFAULT 0"),
        ]:
            if name not in existing:
                con.execute(f"ALTER TABLE withdrawals ADD COLUMN {name} {declaration}")
        con.execute("""CREATE TABLE IF NOT EXISTS facebook_demo_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            demo_uid TEXT NOT NULL,
            demo_full_code TEXT NOT NULL,
            reward_usd REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT,
            reviewed_by INTEGER
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS gift_cards(
            code TEXT PRIMARY KEY, amount_usd REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, redeemed_by INTEGER, redeemed_at TEXT,
            max_uses INTEGER NOT NULL DEFAULT 1, uses_count INTEGER NOT NULL DEFAULT 0,
            expires_at INTEGER NOT NULL DEFAULT 0)""")
        gift_columns = {row["name"] for row in con.execute("PRAGMA table_info(gift_cards)").fetchall()}
        for name, declaration in [
            ("max_uses", "INTEGER NOT NULL DEFAULT 1"),
            ("uses_count", "INTEGER NOT NULL DEFAULT 0"),
            ("expires_at", "INTEGER NOT NULL DEFAULT 0"),
        ]:
            if name not in gift_columns:
                con.execute(f"ALTER TABLE gift_cards ADD COLUMN {name} {declaration}")
        con.execute("""CREATE TABLE IF NOT EXISTS gift_card_redemptions(
            code TEXT NOT NULL, user_id INTEGER NOT NULL, redeemed_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(code,user_id), FOREIGN KEY(code) REFERENCES gift_cards(code),
            FOREIGN KEY(user_id) REFERENCES users(user_id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS wallet_adjustments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,
            action TEXT NOT NULL CHECK(action IN ('ADD','MINUS')),
            amount_usd REAL NOT NULL,
            balance_before REAL NOT NULL,
            balance_after REAL NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('usd_rate','120')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('minimum_withdrawal','1')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('bep20_minimum','10')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('bep20_fee','0.30')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('new_mail_price','')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('old_mail_price','0.30')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('facebook_cookie_price','0.00')")
        con.execute("""CREATE TABLE IF NOT EXISTS bot_updates(
            id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT NOT NULL UNIQUE,
            message TEXT NOT NULL, update_url TEXT NOT NULL DEFAULT '',
            mandatory INTEGER NOT NULL DEFAULT 1, created_by INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS bot_menu_labels(
            language TEXT NOT NULL, menu_key TEXT NOT NULL, label TEXT NOT NULL,
            updated_by INTEGER NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(language, menu_key))""")
        con.execute("""CREATE TABLE IF NOT EXISTS bot_texts(
            language TEXT NOT NULL, text_key TEXT NOT NULL, text TEXT NOT NULL,
            updated_by INTEGER NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(language, text_key))""")
        con.execute("""CREATE TABLE IF NOT EXISTS bot_update_acks(
            user_id INTEGER NOT NULL, version TEXT NOT NULL,
            acknowledged_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id,version))""")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('referral_bonus_bdt','1')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('referral_commission_percent','2')")
        con.execute("""CREATE TABLE IF NOT EXISTS task_drafts(
            admin_id INTEGER PRIMARY KEY, step TEXT NOT NULL, details TEXT NOT NULL DEFAULT '',
            reference_file_id TEXT NOT NULL DEFAULT '', reference_type TEXT NOT NULL DEFAULT '',
            max_members INTEGER NOT NULL DEFAULT 0, reward_usd REAL NOT NULL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS referrals(
            referred_id INTEGER PRIMARY KEY, referrer_id INTEGER NOT NULL,
            bonus_paid INTEGER NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(referred_id) REFERENCES users(user_id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS referral_ledger(
            id INTEGER PRIMARY KEY AUTOINCREMENT, referrer_id INTEGER NOT NULL,
            referred_id INTEGER NOT NULL, kind TEXT NOT NULL, task_id INTEGER NOT NULL DEFAULT 0,
            amount_usd REAL NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(referred_id,kind,task_id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS published_tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_by INTEGER NOT NULL,
            details TEXT NOT NULL, reference_file_id TEXT NOT NULL DEFAULT '',
            reference_type TEXT NOT NULL DEFAULT '', max_members INTEGER NOT NULL,
            reward_usd REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS published_task_translations(
            task_id INTEGER NOT NULL, language TEXT NOT NULL, translated_details TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(task_id,language))""")
        con.execute("""CREATE TABLE IF NOT EXISTS task_claims(
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'claimed',
            claimed_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(task_id,user_id),
            FOREIGN KEY(task_id) REFERENCES published_tasks(id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS task_submissions(
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL, proof_file_id TEXT NOT NULL,
            proof_type TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            submitted_at TEXT DEFAULT CURRENT_TIMESTAMP, reviewed_at TEXT,
            reviewed_by INTEGER, rejection_reason TEXT NOT NULL DEFAULT '',
            UNIQUE(task_id,user_id),
            FOREIGN KEY(task_id) REFERENCES published_tasks(id))""")
        # Keep every rejected attempt as its own record so stale admin buttons
        # cannot accidentally review a member's later retry.
        submission_indexes = con.execute("PRAGMA index_list(task_submissions)").fetchall()
        has_task_user_unique = False
        for index in submission_indexes:
            if index["unique"]:
                cols = [r["name"] for r in con.execute(
                    f"PRAGMA index_info('{index['name']}')"
                ).fetchall()]
                if cols == ["task_id", "user_id"]:
                    has_task_user_unique = True
                    break
        if has_task_user_unique:
            con.execute("""CREATE TABLE task_submissions_new(
                id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL, proof_file_id TEXT NOT NULL,
                proof_type TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                submitted_at TEXT DEFAULT CURRENT_TIMESTAMP, reviewed_at TEXT,
                reviewed_by INTEGER, rejection_reason TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(task_id) REFERENCES published_tasks(id))""")
            con.execute("""INSERT INTO task_submissions_new
                (id,task_id,user_id,proof_file_id,proof_type,status,submitted_at,reviewed_at,reviewed_by,rejection_reason)
                SELECT id,task_id,user_id,proof_file_id,proof_type,status,submitted_at,reviewed_at,reviewed_by,rejection_reason
                FROM task_submissions""")
            con.execute("DROP TABLE task_submissions")
            con.execute("ALTER TABLE task_submissions_new RENAME TO task_submissions")
        con.execute("CREATE INDEX IF NOT EXISTS idx_task_submissions_task_user ON task_submissions(task_id,user_id,status)")

        con.execute("""CREATE TABLE IF NOT EXISTS demo_external_jobs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            label TEXT NOT NULL DEFAULT 'Job',
            demo_email TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','processing','approved','rejected')),
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_by INTEGER
        )""")
        demo_job_cols = {row["name"] for row in con.execute("PRAGMA table_info(demo_external_jobs)")}
        if "demo_email" not in demo_job_cols:
            con.execute("ALTER TABLE demo_external_jobs ADD COLUMN demo_email TEXT NOT NULL DEFAULT ''")

def setting(key, default="0"):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default

def set_setting(key, value):
    with db() as con:
        con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

def save_task_draft(admin_id, data):
    with db() as con:
        con.execute("""INSERT INTO task_drafts(admin_id,step,details,reference_file_id,reference_type,max_members,reward_usd,updated_at)
            VALUES(?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
            ON CONFLICT(admin_id) DO UPDATE SET step=excluded.step,details=excluded.details,
            reference_file_id=excluded.reference_file_id,reference_type=excluded.reference_type,
            max_members=excluded.max_members,reward_usd=excluded.reward_usd,updated_at=CURRENT_TIMESTAMP""",
            (admin_id, data.get("task_builder_step", ""), data.get("task_details", ""),
             data.get("task_reference_file_id", ""), data.get("task_reference_type", ""),
             int(data.get("task_max_members", 0) or 0), float(data.get("task_reward", 0) or 0)))

def money(value):
    return f"${float(value):.2f}"

def current_usd_rate():
    try:
        rate = float(setting("usd_rate", "120"))
        return rate if rate > 0 else 120.0
    except (TypeError, ValueError):
        return 120.0

def balance_pair(value, rate=None):
    # BDT is recalculated from the current admin-configured rate on every display.
    usd = float(value or 0)
    active_rate = current_usd_rate() if rate is None else float(rate)
    return f"{money(usd)} | ৳{usd * active_rate:,.2f} BDT"

def is_admin(uid):
    return uid in ADMIN_IDS

CHANNEL_MEMBER_CACHE_TTL = 60.0
_channel_member_cache = {}

async def is_channel_member(bot, user_id, force_refresh=False):
    """Cache membership briefly so each menu tap does not make repeated Telegram API calls."""
    now = time.monotonic()
    cached = _channel_member_cache.get(user_id)
    if not force_refresh and cached and now - cached[0] < CHANNEL_MEMBER_CACHE_TTL:
        return cached[1]
    try:
        member = await bot.get_chat_member(CHANNEL_USERNAME, user_id)
        is_member = member.status in ("creator", "administrator", "member") or (member.status == "restricted" and getattr(member, "is_member", False))
        _channel_member_cache[user_id] = (now, is_member)
        return is_member
    except Exception:
        log.exception("Channel membership check failed for user %s", user_id)
        return False

async def notify_admins(context, message):
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(chat_id=admin_id, text=message)
        except Exception:
            log.exception("Could not notify admin %s", admin_id)

async def notify_user(context, user_id, message):
    try:
        await context.bot.send_message(chat_id=user_id, text=message)
    except Exception:
        log.exception("Could not notify user %s", user_id)

async def notify_admin_review(context, message, kind, item_id):
    markup = review_buttons(kind, item_id)
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(chat_id=admin_id, text=message, reply_markup=markup)
        except Exception:
            log.exception("Could not send review buttons to admin %s", admin_id)


def remember_user(update: Update):
    u = update.effective_user
    with db() as con:
        con.execute(
            "INSERT INTO users(user_id,username,first_name) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username,first_name=excluded.first_name",
            (u.id, u.username or "", u.first_name or "")
        )

def profile_name():
    # Short fictional simple handle: uncommon short first + last name repeated twice + year.
    # The generated username stays within 6-30 characters.
    first_names = [
        "kael", "ziv", "evren", "cyr", "oren", "nyx",
        "aero", "elric", "soren", "vael", "luca", "orin"
    ]
    surnames = [
        "voss", "wyre", "kerr", "vale", "rune", "wren",
        "ash", "fenn", "thorne", "slade", "lowe", "quill"
    ]
    for _ in range(300):
        first = secrets.choice(first_names)
        last = secrets.choice(surnames)
        year = str(2000 + secrets.randbelow(10))
        full_name = f"{first}{last}"
        candidate = f"{full_name}{full_name}{year}".lower()
        if 6 <= len(candidate) <= 30:
            return candidate
    return "kaelvosskaelvoss2004"
def demo_profile_password():
    # Strong fictional password: 15-20 characters with mixed case,
    # digits, and symbols (including '#'). This is not an account credential.
    alphabet = string.ascii_letters + string.digits + "#@!$%&*?"
    length = 15 + secrets.randbelow(6)
    chars = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        "#",
    ]
    chars.extend(secrets.choice(alphabet) for _ in range(length - len(chars)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)

def fake_birth_date():
    # A generated fictional date within calendar year 2000.
    month = secrets.randbelow(12) + 1
    days = calendar.monthrange(2000, month)[1]
    day = secrets.randbelow(days) + 1
    return date(2000, month, day).isoformat()

async def enforce_channel_gate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Block every non-member update except /start and the two join-gate actions."""
    user = update.effective_user
    if not user or not (update.message or update.callback_query):
        return
    uid = user.id
    message_text = (update.message.text or "").strip() if update.message else ""
    command = message_text.split(maxsplit=1)[0].split("@", 1)[0] if message_text.startswith("/") else ""
    callback_data = update.callback_query.data if update.callback_query else ""
    allowed = command == "/start" or message_text in ("📢 JOIN CHANNEL", "✅ I HAVE JOINED — VERIFY", "✅ আমি জয়েন করেছি — চেক করুন") or callback_data == "channel_verify"
    if allowed or await is_channel_member(context.bot, uid):
        return
    if update.callback_query:
        await update.callback_query.answer("Please join the channel first.", show_alert=True)
    await context.bot.send_message(chat_id=uid, text=language_text(uid, "join"), reply_markup=JOIN_GATE)
    raise ApplicationHandlerStop

def apply_referral_join_bonus(con, referred_id):
    referral = con.execute("SELECT referrer_id,bonus_paid FROM referrals WHERE referred_id=?", (referred_id,)).fetchone()
    if not referral or referral["bonus_paid"]:
        return None
    referrer_id = referral["referrer_id"]
    bonus_bdt = max(0.0, float(setting("referral_bonus_bdt", "1")))
    bonus_usd = round(bonus_bdt / max(float(setting("usd_rate", "120")), 0.000001), 6)
    if bonus_usd > 0:
        cur = con.execute("INSERT OR IGNORE INTO referral_ledger(referrer_id,referred_id,kind,task_id,amount_usd) VALUES(?,?, 'bonus', 0, ?)", (referrer_id, referred_id, bonus_usd))
        if cur.rowcount == 1:
            con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (bonus_usd, referrer_id))
    con.execute("UPDATE referrals SET bonus_paid=1 WHERE referred_id=? AND bonus_paid=0", (referred_id,))
    return (referrer_id, bonus_bdt, bonus_usd)


def apply_referral_commission(con, context, referred_id, earning_kind, earning_id, reward_usd):
    referral = con.execute("SELECT referrer_id FROM referrals WHERE referred_id=?", (referred_id,)).fetchone()
    if not referral:
        return None
    percent = max(0.0, min(100.0, float(setting("referral_commission_percent", "2"))))
    commission = round(max(0.0, float(reward_usd or 0)) * percent / 100.0, 6)
    if commission <= 0:
        return None
    cur = con.execute("INSERT OR IGNORE INTO referral_ledger(referrer_id,referred_id,kind,task_id,amount_usd) VALUES(?,?,?,?,?)",
                      (referral["referrer_id"], referred_id, "commission_" + str(earning_kind), int(earning_id), commission))
    if cur.rowcount == 1:
        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (commission, referral["referrer_id"]))
        message = (f"💸 Referral commission received! Your invited member (ID: {referred_id}) completed an approved {earning_kind} reward. "
                   f"Commission: {money(commission)} ({percent:g}%) added to your wallet.")
        context.application.create_task(notify_user(context, referral["referrer_id"], message))
        return (referral["referrer_id"], commission, percent)
    return None


async def animate_membership_verification(message):
    """Show the same short progress-bar animation used by withdrawal submission."""
    progress = await message.reply_text("⏳ MEMBERSHIP VERIFYING\n[░░░░░░░░░░] 0%")
    for percent, bar, pause in (
        (1, "█░░░░░░░░░", 0.35),
        (50, "█████░░░░░", 0.55),
        (90, "█████████░", 0.55),
        (100, "██████████", 0.35),
    ):
        await asyncio.sleep(pause)
        await progress.edit_text(f"⏳ MEMBERSHIP VERIFYING\n[{bar}] {percent}%")
    await progress.edit_text("✅ CHANNEL MEMBERSHIP VERIFIED!")


async def process_referral_join_bonus(context, referred_id):
    if not await is_channel_member(context.bot, referred_id):
        return
    with db() as con:
        result = apply_referral_join_bonus(con, referred_id)
    if result:
        referrer_id, bonus_bdt, bonus_usd = result
        await notify_user(context, referrer_id,
            f"🎉 Referral bonus received! Your invited member (ID: {referred_id}) joined the required channel. "
            f"Bonus: ৳{bonus_bdt:g} ({money(bonus_usd)}) added to your wallet.")


async def channel_membership_changed(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Update cached membership immediately when Telegram reports a channel change."""
    event = update.chat_member
    if not event or (event.chat.username or "").lower() != CHANNEL_USERNAME.lstrip("@").lower():
        return
    member = event.new_chat_member
    is_member = member.status in ("member", "administrator", "creator") or (member.status == "restricted" and getattr(member, "is_member", False))
    _channel_member_cache[member.user.id] = (time.monotonic(), is_member)
    if member.user.id == context.bot.id:
        return
    if member.status in ("member", "administrator", "creator"):
        await process_referral_join_bonus(context, member.user.id)
    elif member.status in ("left", "kicked"):
        try:
            await context.bot.send_message(
                chat_id=member.user.id,
                text=language_text(member.user.id, "join"),
                reply_markup=JOIN_GATE,
            )
        except Exception:
            log.info("Could not send channel-leave notice to user %s", member.user.id)

async def channel_verify_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id
    if not await is_channel_member(context.bot, uid, force_refresh=True):
        await query.answer("Please join the channel first, then verify again.", show_alert=True)
        return

    await query.answer("Channel membership verified.")
    await animate_membership_verification(query.message)
    await process_referral_join_bonus(context, uid)
    with db() as con:
        row = con.execute("SELECT language FROM users WHERE user_id=?", (uid,)).fetchone()

    if not row or not row["language"]:
        lang = user_language(uid)
        back = submenu_label("BACK", lang)
        keyboard = make_reply_keyboard([
            ["🇧🇩 বাংলা", "🇬🇧 English"],
            ["🇮🇳 हिन्दी", "🇵🇰 اردو"],
            ["🇸🇦 العربية"],
            [back],
        ])
        await query.message.reply_text(LANGUAGE_TEXT[lang]["choose"], reply_markup=keyboard)
        return

    await query.message.reply_text(
        "Membership verified! Welcome to SM GMAIL FARMER BOT.",
        reply_markup=main_menu(uid),
    )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    log.info("Received /start from Telegram user %s", update.effective_user.id if update.effective_user else "unknown")
    remember_user(update)
    if context.args and context.args[0].startswith("ref_"):
        try:
            referrer_id = int(context.args[0][4:])
            referred_id = update.effective_user.id
            if referrer_id != referred_id:
                with db() as con:
                    exists = con.execute("SELECT 1 FROM users WHERE user_id=?", (referrer_id,)).fetchone()
                    if exists:
                        con.execute("INSERT OR IGNORE INTO referrals(referred_id,referrer_id) VALUES(?,?)", (referred_id, referrer_id))
        except (ValueError, IndexError):
            pass
    context.user_data.clear()
    uid = update.effective_user.id
    if not await is_channel_member(context.bot, uid, force_refresh=True):
        join_message = language_text(uid, "join") + f"\n\nChannel: {CHANNEL_URL}"
        await reply_to_context(update.message, join_message, reply_markup=JOIN_GATE)
        return
    await process_referral_join_bonus(context, uid)
    with db() as con:
        row = con.execute("SELECT language FROM users WHERE user_id=?", (uid,)).fetchone()
    if not row or not row["language"]:
        await language_prompt(update)
        return
    lang = user_language(uid)
    price = setting("new_mail_price", "").strip()
    welcome = (
        "👋 Welcome to SM GMAIL FARMER BOT\n\n"
        "Welcome! Your smart platform is ready.\n\n"
        "📩 Explore services, track submissions and check your rewards.\n\n"
        "Thank you for staying with SM TEAM."
    )
    await update.message.reply_text(welcome, reply_markup=main_menu(update.effective_user.id))

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await reply_to_context(update.message, 
        "User commands: /start, /balance\nAdmin review: use the APPROVE / REJECT buttons in Admin Panel. "
        "Other admin settings commands: /setrate, /setwithdrawsetting, /setrefbonus, /setrefcommission, /setnewmailprice, /giftcard, /credit.",
        reply_markup=main_menu(update.effective_user.id)
    )

_fx_rate_cache = {"timestamp": 0, "rates": {}}

async def get_usd_fx_rates():
    now = time.time()
    if _fx_rate_cache["rates"] and now - _fx_rate_cache["timestamp"] < 3600:
        return _fx_rate_cache["rates"]
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.get("https://open.er-api.com/v6/latest/USD")
            response.raise_for_status()
            data = response.json()
        if data.get("result") == "success" and isinstance(data.get("rates"), dict):
            _fx_rate_cache["rates"] = data["rates"]
            _fx_rate_cache["timestamp"] = now
    except Exception:
        log.warning("Could not refresh currency exchange rates")
    return _fx_rate_cache["rates"]

def wallet_keyboard(uid):
    # Keep wallet actions on Telegram's persistent bottom reply keyboard.
    # Each button uses one emoji only and is handled by the normal message router.
    return make_reply_keyboard([
        ["💸 WITHDRAW NOW"],
        ["🌍 CHANGE CURRENCY"],
        ["🔙 BACK"]
    ])

async def local_currency_balance(uid, balance):
    with db() as con:
        row = con.execute("SELECT currency_country,currency_code,currency_symbol FROM users WHERE user_id=?", (uid,)).fetchone()
    country = row["currency_country"] if row else "Bangladesh"
    code = row["currency_code"] if row else "BDT"
    symbol = row["currency_symbol"] if row else "৳"
    if code == "BDT":
        rate = current_usd_rate()
    else:
        rates = await get_usd_fx_rates()
        rate = float(rates.get(code, 0) or 0)
    converted = f"{symbol}{float(balance or 0) * rate:,.2f} {code}" if rate > 0 else f"Unavailable ({code})"
    return country, code, converted

async def wallet_text(uid, telegram_user=None):
    # Summary only: identity, available balance, total approved income and withdrawals.
    with db() as con:
        user_row = con.execute("SELECT balance_usd FROM users WHERE user_id=?", (uid,)).fetchone()
        profile = con.execute("SELECT COALESCE(SUM(reward_usd),0) AS total FROM profiles WHERE user_id=? AND status='approved'", (uid,)).fetchone()
        facebook = con.execute("SELECT COALESCE(SUM(reward_usd),0) AS total FROM facebook_demo_requests WHERE user_id=? AND status='approved'", (uid,)).fetchone()
        legacy_tasks = con.execute("SELECT COALESCE(SUM(reward_usd),0) AS total FROM tasks WHERE user_id=? AND status='approved'", (uid,)).fetchone()
        published_tasks = con.execute("""SELECT COALESCE(SUM(p.reward_usd),0) AS total
            FROM task_submissions s JOIN published_tasks p ON p.id=s.task_id
            WHERE s.user_id=? AND s.status='approved'""", (uid,)).fetchone()
        referral_bonus = con.execute("SELECT COALESCE(SUM(amount_usd),0) AS total FROM referral_ledger WHERE referrer_id=? AND kind='bonus'", (uid,)).fetchone()
        referral_commission = con.execute("SELECT COALESCE(SUM(amount_usd),0) AS total FROM referral_ledger WHERE referrer_id=? AND kind<>'bonus'", (uid,)).fetchone()
        withdrawn = con.execute("SELECT COALESCE(SUM(amount_usd),0) AS total FROM withdrawals WHERE user_id=? AND status='approved'", (uid,)).fetchone()

    balance = float(user_row["balance_usd"] or 0) if user_row else 0.0
    total_income = sum(float(row["total"] or 0) for row in (profile, facebook, legacy_tasks, published_tasks, referral_bonus, referral_commission))
    total_withdrawn = float(withdrawn["total"] or 0)
    country, code, converted = await local_currency_balance(uid, balance)
    _, _, income_local = await local_currency_balance(uid, total_income)
    _, _, withdrawn_local = await local_currency_balance(uid, total_withdrawn)
    lang = user_language(uid)
    labels = {
        "bn": {"wallet":"ওয়ালেট ব্যালেন্স","name":"নাম","id":"টেলিগ্রাম আইডি","main":"বর্তমান ব্যালেন্স","income":"মোট আয়","withdrawn":"মোট উত্তোলন","selected":"নির্বাচিত মুদ্রা"},
        "en": {"wallet":"WALLET BALANCE","name":"Name","id":"Telegram ID","main":"AVAILABLE BALANCE","income":"TOTAL INCOME","withdrawn":"TOTAL WITHDRAWN","selected":"Selected currency"},
        "hi": {"wallet":"वॉलेट बैलेंस","name":"नाम","id":"टेलीग्राम आईडी","main":"उपलब्ध बैलेंस","income":"कुल कमाई","withdrawn":"कुल निकासी","selected":"चुनी गई मुद्रा"},
        "ur": {"wallet":"والیٹ بیلنس","name":"نام","id":"ٹیلیگرام آئی ڈی","main":"دستیاب بیلنس","income":"کل آمدنی","withdrawn":"کل نکلوائی گئی رقم","selected":"منتخب کرنسی"},
        "ar": {"wallet":"رصيد المحفظة","name":"الاسم","id":"معرّف تيليجرام","main":"الرصيد المتاح","income":"إجمالي الدخل","withdrawn":"إجمالي المسحوبات","selected":"العملة المحددة"},
    }
    t = labels.get(lang, labels["en"])
    full_name = (getattr(telegram_user, "full_name", None) or getattr(telegram_user, "first_name", None) or "Not available").strip()
    divider = "━━━━━━━━━━━━━━━━━━"
    return (
        f"💼 {t['wallet']}\n"
        f"{divider}\n"
        f"👤 {t['name']}: {full_name}\n"
        f"🆔 {t['id']}: {uid}\n"
        f"{divider}\n"
        f"💰 {t['main']}\n"
        f"🟢 {money(balance)} USD\n"
        f"🟢 ≈ {converted}\n"
        f"{divider}\n"
        f"📈 {t['income']}\n"
        f"🟢 {money(total_income)} USD | {income_local}\n\n"
        f"💸 {t['withdrawn']}\n"
        f"🟠 {money(total_withdrawn)} USD | {withdrawn_local}\n"
        f"{divider}\n"
        f"🌍 {t['selected']}: {country} ({code})"
    )

async def show_wallet(update, uid, context=None):
    if context is not None:
        context.user_data["wallet_menu_active"] = True
    await reply_to_context(update.message, await wallet_text(uid, update.effective_user), reply_markup=wallet_keyboard(uid))

_wallet_country_cache = {"items": [], "updated_at": 0}

async def search_wallet_countries(query):
    # Prefer the live country catalogue, but keep a local fallback so a
    # temporary REST Countries/network failure never makes valid countries fail.
    fallback = [
        ("Bangladesh", "BD", "BDT", "Bangladeshi taka", "৳", ["bangladesh"]),
        ("India", "IN", "INR", "Indian rupee", "₹", ["bharat"]),
        ("Pakistan", "PK", "PKR", "Pakistani rupee", "₨", []),
        ("Nepal", "NP", "NPR", "Nepalese rupee", "₨", []),
        ("Sri Lanka", "LK", "LKR", "Sri Lankan rupee", "Rs", []),
        ("United States", "US", "USD", "United States dollar", "$", ["usa", "united states of america"]),
        ("United Kingdom", "GB", "GBP", "British pound", "£", ["uk", "great britain"]),
        ("United Arab Emirates", "AE", "AED", "UAE dirham", "د.إ", ["uae"]),
        ("Saudi Arabia", "SA", "SAR", "Saudi riyal", "﷼", []),
        ("Malaysia", "MY", "MYR", "Malaysian ringgit", "RM", []),
        ("Singapore", "SG", "SGD", "Singapore dollar", "$", []),
        ("Indonesia", "ID", "IDR", "Indonesian rupiah", "Rp", []),
        ("Philippines", "PH", "PHP", "Philippine peso", "₱", []),
        ("Thailand", "TH", "THB", "Thai baht", "฿", []),
        ("Canada", "CA", "CAD", "Canadian dollar", "$", []),
        ("Australia", "AU", "AUD", "Australian dollar", "$", []),
        ("Germany", "DE", "EUR", "Euro", "€", []),
        ("France", "FR", "EUR", "Euro", "€", []),
        ("Italy", "IT", "EUR", "Euro", "€", []),
        ("Spain", "ES", "EUR", "Euro", "€", []),
        ("Japan", "JP", "JPY", "Japanese yen", "¥", []),
        ("South Korea", "KR", "KRW", "South Korean won", "₩", ["korea"]),
        ("China", "CN", "CNY", "Chinese yuan", "¥", []),
        ("Turkey", "TR", "TRY", "Turkish lira", "₺", ["turkiye"]),
        ("Nigeria", "NG", "NGN", "Nigerian naira", "₦", []),
        ("South Africa", "ZA", "ZAR", "South African rand", "R", []),
        ("Qatar", "QA", "QAR", "Qatari riyal", "﷼", []),
        ("Kuwait", "KW", "KWD", "Kuwaiti dinar", "د.ك", []),
        ("Oman", "OM", "OMR", "Omani rial", "ر.ع.", []),
        ("Bahrain", "BH", "BHD", "Bahraini dinar", ".د.ب", []),
    ]
    fallback_items = [
        {"country": name, "official": name, "country_code": cc, "currency_code": code,
         "currency_name": cname, "symbol": symbol, "aliases": aliases}
        for name, cc, code, cname, symbol, *rest in fallback
        for aliases in (rest[0] if rest else [],)
    ]
    try:
        now = time.time()
        if not _wallet_country_cache["items"] or now - _wallet_country_cache["updated_at"] > 86400:
            async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
                response = await client.get(
                    "https://restcountries.com/v3.1/all",
                    params={"fields": "name,cca2,currencies"}
                )
                response.raise_for_status()
                data = response.json()
            catalogue = []
            for item in data:
                currencies = item.get("currencies") or {}
                if not currencies:
                    continue
                code, details = next(iter(currencies.items()))
                name_data = item.get("name") or {}
                name = name_data.get("common", "")
                official = name_data.get("official", "")
                country_code = item.get("cca2", "")
                if name and country_code and code:
                    catalogue.append({
                        "country": name, "official": official,
                        "country_code": country_code, "currency_code": code,
                        "currency_name": details.get("name", code),
                        "symbol": details.get("symbol", code), "aliases": []
                    })
            if catalogue:
                _wallet_country_cache["items"] = catalogue
                _wallet_country_cache["updated_at"] = now
        catalogue = _wallet_country_cache["items"] or fallback_items
    except Exception:
        log.exception("Country currency catalogue lookup failed; using local country list")
        catalogue = _wallet_country_cache["items"] or fallback_items

    needle = " ".join((query or "").casefold().strip().split())
    if not needle:
        return []
    matches = [
        item for item in catalogue
        if needle == item["country"].casefold()
        or needle in item["country"].casefold()
        or needle in item.get("official", "").casefold()
        or any(needle in alias.casefold() for alias in item.get("aliases", []))
    ]
    # Add curated aliases even when the live API is available.
    for item in fallback_items:
        if any(needle == alias.casefold() for alias in item["aliases"]):
            if not any(x["country_code"] == item["country_code"] for x in matches):
                matches.append(item)
    matches.sort(key=lambda item: (
        item["country"].casefold() != needle,
        item["country"].casefold()
    ))
    return matches[:10]

async def setwithdrawsetting(update, context):
    if not await admin_only(update): return
    allowed = {"usdt_minimum", "usdt_fee", "bdt_minimum", "bdt_flat_fee", "bdt_flat_limit", "bdt_percent_fee"}
    try:
        key, value = context.args[0], float(context.args[1])
        if key not in allowed or value < 0: raise ValueError()
        if key in ("usdt_minimum", "bdt_minimum", "bdt_flat_limit") and value <= 0: raise ValueError()
        if key == "bdt_percent_fee" and value > 100: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /setwithdrawsetting KEY VALUE\nKeys: usdt_minimum, usdt_fee, bdt_minimum, bdt_flat_fee, bdt_flat_limit, bdt_percent_fee")
        return
    set_setting(key, value)
    await reply_to_context(update.message, f"Withdrawal setting updated: {key} = {value:g}")

async def setrefbonus(update, context):
    if not await admin_only(update): return
    try:
        amount = float(context.args[0])
        if amount < 0: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /setrefbonus 1")
        return
    set_setting("referral_bonus_bdt", amount)
    await reply_to_context(update.message, f"Referral first-task bonus set to ৳{amount:g}.")

async def setnewmailprice(update, context):
    if not await admin_only(update): return
    try:
        amount = round(float(context.args[0]), 2)
        if amount < 0: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /setnewmailprice 0.50")
        return
    set_setting("new_mail_price", amount)
    await reply_to_context(update.message, f"NEW MAIL price updated: {money(amount)}")


async def setrefcommission(update, context):
    if not await admin_only(update): return
    try:
        percent = float(context.args[0])
        if percent < 0 or percent > 100: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /setrefcommission 2")
        return
    set_setting("referral_commission_percent", percent)
    await reply_to_context(update.message, f"Referral task commission set to {percent:g}%.")

async def task_media_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return
    uid = update.effective_user.id
    if context.user_data.get("old_mail_step") == "twofa_screenshot_upload":
        if update.message.photo:
            context.user_data["old_mail_data"]["demo_screenshot_file_id"] = update.message.photo[-1].file_id
            context.user_data["old_mail_data"]["demo_screenshot_type"] = "photo"
        elif update.message.document and (update.message.document.mime_type or "").startswith("image/"):
            context.user_data["old_mail_data"]["demo_screenshot_file_id"] = update.message.document.file_id
            context.user_data["old_mail_data"]["demo_screenshot_type"] = "document"
        else:
            await reply_to_context(update.message, "Please upload an image from Gallery or Files. Only a fictional simple image with all personal/security details removed is accepted.")
            return
        context.user_data["old_mail_step"] = "twofa_screenshot_received"
        await reply_to_context(update.message, "✅ Simple screenshot received. Press USE UPLOADED SCREENSHOT to continue. Do not upload real account or authenticator screens.", reply_markup=make_reply_keyboard([["✅ USE UPLOADED SCREENSHOT"], ["🔙 BACK", "❌ CANCEL"]]))
        return
    pending_withdrawal_proof = context.user_data.get("awaiting_withdrawal_proof_photo")
    if is_admin(uid) and pending_withdrawal_proof:
        if not update.message.photo:
            await reply_to_context(update.message, "Please send the payment screenshot as a photo, or choose NO SCREENSHOT.")
            return
        file_id = update.message.photo[-1].file_id
        with db() as con:
            row = con.execute(
                "SELECT user_id,method,amount_usd,currency,gross_amount,fee_amount,net_amount FROM withdrawals WHERE id=? AND status='pending'",
                (pending_withdrawal_proof,)
            ).fetchone()
            changed = con.execute(
                "UPDATE withdrawals SET status='approved',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",
                (uid, pending_withdrawal_proof)
            ) if row else None
        context.user_data.pop("awaiting_withdrawal_proof_photo", None)
        if not row or not changed or changed.rowcount != 1:
            await reply_to_context(update.message, "This withdrawal is no longer pending.", reply_markup=ADMIN_MENU)
            return
        wallet_name = row["method"] or row["currency"]
        caption = (
            f"✅ WITHDRAWAL CONFIRMED\n\n"
            f"Your withdrawal #{pending_withdrawal_proof} has been confirmed.\n"
            f"Please check your {wallet_name} wallet for the balance.\n\n"
            f"Amount received: {row['net_amount']:.2f} {row['currency']}"
        )
        try:
            await context.bot.send_photo(chat_id=row["user_id"], photo=file_id, caption=caption)
            await reply_to_context(update.message, f"✅ Withdrawal #{pending_withdrawal_proof} approved. Screenshot proof sent to the member.", reply_markup=ADMIN_MENU)
        except Exception:
            log.exception("Could not deliver withdrawal proof to user")
            await reply_to_context(update.message, "Payment marked approved, but screenshot delivery failed. Please contact the member and resend manually.", reply_markup=ADMIN_MENU)
        return
    if is_admin(uid) and not context.user_data.get("task_builder_step"):
        with db() as con:
            draft = con.execute("SELECT * FROM task_drafts WHERE admin_id=?", (uid,)).fetchone()
        if draft:
            context.user_data.update({
                "task_builder_step": draft["step"], "task_details": draft["details"],
                "task_reference_file_id": draft["reference_file_id"],
                "task_reference_type": draft["reference_type"],
                "task_max_members": draft["max_members"], "task_reward": draft["reward_usd"]
            })
    step = context.user_data.get("task_builder_step")
    if step == "reference_media" and is_admin(uid):
        if update.message.photo:
            context.user_data["task_reference_file_id"] = update.message.photo[-1].file_id
            context.user_data["task_reference_type"] = "photo"
        elif update.message.video:
            context.user_data["task_reference_file_id"] = update.message.video.file_id
            context.user_data["task_reference_type"] = "video"
        else:
            await reply_to_context(update.message, "Send a photo or video, or type SKIP.")
            return
        context.user_data["task_builder_step"] = "max_members"
        save_task_draft(uid, context.user_data)
        await reply_to_context(update.message, "Reference media saved. Enter the maximum number of members who can take this task:")
        return
    task_id = context.user_data.get("awaiting_task_proof")
    if task_id:
        if update.message.photo:
            context.user_data["task_proof_file_id"] = update.message.photo[-1].file_id
            context.user_data["task_proof_type"] = "photo"
        elif update.message.video:
            context.user_data["task_proof_file_id"] = update.message.video.file_id
            context.user_data["task_proof_type"] = "video"
        else:
            await reply_to_context(update.message, "Please send a screenshot photo or proof video.")
            return
        context.user_data["awaiting_task_proof"] = None
        context.user_data["awaiting_task_submit"] = task_id
        await reply_to_context(update.message, "Proof received. Press 📨 SEND TO ADMIN when you are ready.", reply_markup=make_reply_keyboard([["📨 SEND TO ADMIN"], ["🔙 BACK"]], resize_keyboard=True))
        return
    if context.user_data.get("broadcast_waiting_media") and is_admin(uid):
        file_id = update.message.photo[-1].file_id if update.message.photo else (update.message.video.file_id if update.message.video else "")
        kind = "photo" if update.message.photo else ("video" if update.message.video else "")
        if not file_id:
            await reply_to_context(update.message, "Send a photo or video, or type CANCEL.")
            return
        caption = update.message.caption or ""
        context.user_data.clear()
        with db() as con:
            recipients = [r["user_id"] for r in con.execute("SELECT user_id FROM users").fetchall()]
        sent = failed = 0
        for target in recipients:
            try:
                if kind == "photo":
                    await context.bot.send_photo(target, file_id, caption=caption[:1000])
                else:
                    await context.bot.send_video(target, file_id, caption=caption[:1000])
                sent += 1
            except Exception:
                failed += 1
        await reply_to_context(update.message, f"Broadcast complete. Delivered: {sent}; failed: {failed}.", reply_markup=ADMIN_MENU)

async def view_proof(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_only(update): return
    try: sid = int(context.args[0])
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /view_proof SUBMISSION_ID"); return
    with db() as con:
        row = con.execute("SELECT proof_file_id,proof_type,task_id,user_id FROM task_submissions WHERE id=?", (sid,)).fetchone()
    if not row:
        await reply_to_context(update.message, "Submission not found."); return
    caption = f"Proof #{sid} | Task #{row['task_id']} | Member {row['user_id']}"
    if row["proof_type"] == "photo":
        await update.message.reply_photo(row["proof_file_id"], caption=caption)
    else:
        await update.message.reply_video(row["proof_file_id"], caption=caption)

async def approve_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_only(update): return
    try: sid = int(context.args[0])
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /approve_submission SUBMISSION_ID"); return
    with db() as con:
        row = con.execute("""SELECT s.task_id,s.user_id,t.reward_usd FROM task_submissions s
            JOIN published_tasks t ON t.id=s.task_id WHERE s.id=? AND s.status='pending'""", (sid,)).fetchone()
        if not row:
            await reply_to_context(update.message, "Pending submission not found."); return
        capacity = con.execute("""SELECT max_members,(SELECT COUNT(*) FROM task_claims WHERE task_id=? AND status='approved') AS approved_count FROM published_tasks WHERE id=?""", (row["task_id"], row["task_id"])).fetchone()
        if not capacity or capacity["approved_count"] >= capacity["max_members"]:
            await reply_to_context(update.message, "Task limit is already filled by approved submissions. This submission was not approved.", reply_markup=ADMIN_MENU); return
        changed = con.execute("UPDATE task_submissions SET status='approved',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (update.effective_user.id, sid))
        if changed.rowcount != 1:
            await reply_to_context(update.message, "This submission has already been reviewed."); return
        con.execute("UPDATE task_claims SET status='approved' WHERE task_id=? AND user_id=?", (row["task_id"], row["user_id"]))
        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (row["reward_usd"], row["user_id"]))
        referral = con.execute("SELECT referrer_id,bonus_paid FROM referrals WHERE referred_id=?", (row["user_id"],)).fetchone()
        if referral:
            referrer_id = referral["referrer_id"]
            percent = float(setting("referral_commission_percent", "2"))
            commission = round(float(row["reward_usd"]) * percent / 100.0, 6)
            if commission > 0:
                con.execute("INSERT OR IGNORE INTO referral_ledger(referrer_id,referred_id,kind,task_id,amount_usd) VALUES(?,?, 'commission', ?, ?)", (referrer_id, row["user_id"], row["task_id"], commission))
                if con.execute("SELECT changes()").fetchone()[0]:
                    con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (commission, referrer_id))
            if not referral["bonus_paid"]:
                bonus_bdt = float(setting("referral_bonus_bdt", "1"))
                bonus_usd = round(bonus_bdt / max(float(setting("usd_rate", "120")), 0.000001), 6)
                con.execute("INSERT OR IGNORE INTO referral_ledger(referrer_id,referred_id,kind,task_id,amount_usd) VALUES(?,?, 'bonus', 0, ?)", (referrer_id, row["user_id"], bonus_usd))
                if con.execute("SELECT changes()").fetchone()[0]:
                    con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (bonus_usd, referrer_id))
                con.execute("UPDATE referrals SET bonus_paid=1 WHERE referred_id=? AND bonus_paid=0", (row["user_id"],))
    await reply_to_context(update.message, f"Submission #{sid} approved. {money(row['reward_usd'])} credited.")
    await notify_user(context, row["user_id"], f"Your task #{row['task_id']} proof was approved. {money(row['reward_usd'])} has been credited.")

async def reject_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await admin_only(update): return
    try: sid = int(context.args[0])
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /reject_submission SUBMISSION_ID reason"); return
    reason = " ".join(context.args[1:]).strip() or "Proof was not accepted."
    with db() as con:
        row = con.execute("SELECT task_id,user_id FROM task_submissions WHERE id=? AND status='pending'", (sid,)).fetchone()
        if not row:
            await reply_to_context(update.message, "Pending submission not found."); return
        changed = con.execute("UPDATE task_submissions SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=?,rejection_reason=? WHERE id=? AND status='pending'", (update.effective_user.id, reason[:500], sid))
        if changed.rowcount != 1:
            await reply_to_context(update.message, "This submission has already been reviewed."); return
        con.execute("UPDATE task_claims SET status='rejected' WHERE task_id=? AND user_id=?", (row["task_id"], row["user_id"]))
    await reply_to_context(update.message, f"Submission #{sid} rejected.")
    await notify_user(context, row["user_id"], f"Your task #{row['task_id']} proof was rejected. Reason: {reason[:500]}")

async def demo_profile_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    if query.data == "demo_profile_cancel":
        context.user_data.pop("profile_preview", None)
        await query.edit_message_text("Profile request cancelled.")
        return
    if query.data != "demo_profile_confirm":
        return
    preview = context.user_data.pop("profile_preview", None)
    if not preview:
        await query.edit_message_text("Preview data is unavailable. Please create the preview again from CREATE MAIL.")
        return
    reward = float(preview.get("reward_usd", 0.17))
    with db() as con:
        cur = con.execute(
            "INSERT INTO profiles(user_id,profile_code,display_name,profile_type,birth_date,demo_email,demo_password,reward_usd) VALUES(?,?,?,?,?,?,?,?)",
            (uid, preview["profile_code"], preview["display_name"], preview["profile_type"],
             preview["birth_date"], "", preview["demo_password"], reward)
        )
        profile_id = cur.lastrowid
    await query.edit_message_text(
        bot_text("new_mail_submitted", user_language(uid), profile_id=profile_id,
                 display=preview["display_name"], demo_password=preview["demo_password"], reward=money(reward))
    )
    admin_buttons = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📋 Copy Name", copy_text=CopyTextButton(text=preview["display_name"])),
            InlineKeyboardButton("📋 Copy Password", copy_text=CopyTextButton(text=preview["demo_password"]))
        ],
        [
            InlineKeyboardButton("✅ APPROVE", callback_data=f"profile_complete:{profile_id}"),
            InlineKeyboardButton("❌ Reject", callback_data=f"profile_reject:{profile_id}")
        ]
    ])
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=(
                    f"📧 PENDING PROFILE ORDER\n"
                    f"Order ID: #{profile_id}\n"
                    f"Source / Type: {preview['profile_type']}\n"
                    f"Profile Name: {preview['display_name']}\n"
                    f"Reward: {money(reward)}\n"
                    f"User ID: {uid}\n"
                    f"Username: @{query.from_user.username if query.from_user.username else 'Not set'}\n"
                    f"Submitted: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} (server time)\n"
                    "Fictional sample record only — not a real Gmail account or inbox."
                ),
                reply_markup=admin_buttons
            )
        except Exception:
            log.exception("Could not notify admin %s about sample profile %s", admin_id, profile_id)


async def facebook_profile_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "facebook_profile_cancel":
        context.user_data.pop("facebook_profile_preview", None)
        context.user_data.pop("facebook_demo_step", None)
        context.user_data.pop("facebook_demo_uid", None)
        await query.edit_message_text("❌ Sample profile cancelled.")
        return
    if query.data == "facebook_profile_confirm":
        preview = context.user_data.get("facebook_profile_preview")
        if not preview:
            await query.edit_message_text("Preview data is unavailable. Please open FACEBOOK COOKIES again.")
            return
        context.user_data["facebook_demo_step"] = "uid"
        await query.edit_message_text(
            "✅ SAMPLE PROFILE CONFIRMED\n\nSend a sample UID (letters or numbers, 1–64 characters). Do not send any real account ID, password, cookie, or session token."
        )
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="Send fictional UID, then press SUBMIT.",
            reply_markup=make_reply_keyboard([["SUBMIT"], ["🔙 BACK"]], resize_keyboard=True)
        )


async def sample_profile_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "sample_profile_confirm":
        context.user_data["facebook_demo_step"] = "uid"
        context.user_data.pop("facebook_demo_uid", None)
        context.user_data.pop("facebook_demo_full_code", None)
        await query.edit_message_text("✅ SAMPLE PROFILE CONFIRMED.\n\nSend the UID (numbers or letters), for example: 556644 or dhff6gy74. Do not send passwords, cookies, or login tokens.")
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="After entering the sample UID, press SUBMIT to continue.",
            reply_markup=make_reply_keyboard([["SUBMIT"], ["🔙 BACK"]], resize_keyboard=True)
        )
    elif query.data == "sample_profile_cancel":
        context.user_data.pop("facebook_demo_step", None)
        context.user_data.pop("facebook_demo_uid", None)
        context.user_data.pop("facebook_demo_full_code", None)
        await query.edit_message_text("❌ SAMPLE PROFILE CANCELLED.")


async def profile_admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not is_admin(query.from_user.id):
        await query.edit_message_reply_markup(reply_markup=None)
        return
    try:
        action, raw_id = query.data.split(":", 1)
        profile_id = int(raw_id)
    except (ValueError, AttributeError):
        return
    with db() as con:
        row = con.execute("SELECT user_id,reward_usd FROM profiles WHERE id=? AND status='pending'", (profile_id,)).fetchone()
        if not row:
            await query.edit_message_text(f"Profile #{profile_id} has already been reviewed or was not found.")
            return
        if action == "profile_complete":
            changed = con.execute("UPDATE profiles SET status='approved',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (query.from_user.id, profile_id))
            if changed.rowcount == 1:
                reward = float(row["reward_usd"] or 0)
                con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (reward, row["user_id"]))
                apply_referral_commission(con, context, row["user_id"], "profile", profile_id, reward)
                outcome = "complete"
            else:
                outcome = "stale"
        elif action == "profile_reject":
            changed = con.execute("UPDATE profiles SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (query.from_user.id, profile_id))
            outcome = "reject" if changed.rowcount == 1 else "stale"
        else:
            return
    if outcome == "complete":
        await query.edit_message_text(f"✅ Profile #{profile_id} completed. {money(reward)} credited once.")
        await notify_user(context, row["user_id"], f"Your profile request #{profile_id} is complete. {money(reward)} has been added to your wallet.")
    elif outcome == "reject":
        await query.edit_message_text(f"❌ Profile #{profile_id} rejected. No reward credited.")
        await notify_user(context, row["user_id"], f"Your profile request #{profile_id} was rejected. No reward was credited.")


def facebook_demo_review_buttons(row):
    # Telegram copy buttons expose values only when an admin taps them.
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📋 COPY UID", copy_text=CopyTextButton(text=row["demo_uid"])),
            InlineKeyboardButton("📋 COPY SAMPLE TEXT", copy_text=CopyTextButton(text=row["demo_full_code"]))
        ],
        [
            InlineKeyboardButton("✅ APPROVE", callback_data=f"facebook_demo:approve:{row['id']}"),
            InlineKeyboardButton("❌ REJECT", callback_data=f"facebook_demo:reject:{row['id']}")
        ]
    ])


async def facebook_demo_review_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer("Admin access only.", show_alert=True)
        return
    await query.answer()
    try:
        _, action, raw_id = query.data.split(":")
        request_id = int(raw_id)
        if action not in ("approve", "reject"):
            raise ValueError()
    except (ValueError, AttributeError):
        return
    with db() as con:
        row = con.execute(
            "SELECT user_id,reward_usd FROM facebook_demo_requests WHERE id=? AND status='pending'",
            (request_id,)
        ).fetchone()
        if not row:
            await query.edit_message_text(f"Facebook request #{request_id} was already reviewed or not found.")
            return
        changed = con.execute(
            "UPDATE facebook_demo_requests SET status=?,reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",
            ("approved" if action == "approve" else "rejected", query.from_user.id, request_id)
        )
        if changed.rowcount != 1:
            await query.edit_message_text(f"Facebook request #{request_id} was already reviewed.")
            return
        reward = float(row["reward_usd"] or 0)
        if action == "approve":
            con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (reward, row["user_id"]))
            apply_referral_commission(con, context, row["user_id"], "facebook_demo", request_id, reward)
    if action == "approve":
        await query.edit_message_text(f"✅ Facebook request #{request_id} approved. {money(reward)} credited once.")
        await notify_user(context, row["user_id"], f"Your Facebook request #{request_id} was approved. {money(reward)} has been added to your wallet.")
    else:
        await query.edit_message_text(f"❌ Facebook request #{request_id} rejected. No reward credited.")
        await notify_user(context, row["user_id"], f"Your Facebook request #{request_id} was rejected. No reward was credited.")


def review_buttons(kind, item_id):
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ APPROVE", callback_data=f"review:{kind}:approve:{item_id}"),
        InlineKeyboardButton("❌ REJECT", callback_data=f"review:{kind}:reject:{item_id}")
    ]])


async def oldmail_view_photo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer("Admin only.", show_alert=True)
        return
    await query.answer()
    try:
        profile_id = int(query.data.split(":", 1)[1])
    except (ValueError, AttributeError):
        return
    with db() as con:
        row = con.execute(
            "SELECT old_mail_demo_screenshot_file_id,old_mail_demo_screenshot_type FROM profiles WHERE id=? AND profile_type='OLD MAIL'",
            (profile_id,),
        ).fetchone()
    if not row or not row["old_mail_demo_screenshot_file_id"]:
        await query.message.reply_text("No simple photo is attached to this order.")
        return
    file_id = row["old_mail_demo_screenshot_file_id"]
    # Show the requested image in the same admin chat where VIEW PHOTO was pressed.
    # This works both in the admin's private chat and in an admin group/panel.
    chat_id = query.message.chat_id if query.message else query.from_user.id
    reply_to = query.message.message_id if query.message else None
    if row["old_mail_demo_screenshot_type"] == "document":
        await context.bot.send_document(
            chat_id=chat_id, document=file_id,
            caption=f"OLD MAIL simple photo — Order #{profile_id}",
            reply_to_message_id=reply_to,
        )
    else:
        await context.bot.send_photo(
            chat_id=chat_id, photo=file_id,
            caption=f"OLD MAIL simple photo — Order #{profile_id}",
            reply_to_message_id=reply_to,
        )


def profile_review_buttons(row):
    if str(row["profile_type"] if "profile_type" in row.keys() else "").upper() == "OLD MAIL":
        mail_value = row["demo_email"] if "demo_email" in row.keys() else ""
        buttons = [[
            InlineKeyboardButton("📋 COPY GMAIL", copy_text=CopyTextButton(text=mail_value or "")),
            InlineKeyboardButton("📋 COPY PASSWORD", copy_text=CopyTextButton(text=row["demo_password"] or ""))
        ]]
        # Add only the action(s) for data actually submitted with this simple order.
        if "old_mail_demo_screenshot_file_id" in row.keys() and row["old_mail_demo_screenshot_file_id"]:
            buttons.append([InlineKeyboardButton("🖼️ VIEW PHOTO", callback_data=f"oldmail_view_photo:{row['id']}")])
        if "old_mail_demo_code" in row.keys() and row["old_mail_demo_code"]:
            buttons.append([InlineKeyboardButton("📋 COPY CODE", copy_text=CopyTextButton(text=row["old_mail_demo_code"]))])
        buttons.append([
            InlineKeyboardButton("✅ APPROVE", callback_data=f"review:profile:approve:{row['id']}"),
            InlineKeyboardButton("❌ REJECT", callback_data=f"review:profile:reject:{row['id']}")
        ])
        return InlineKeyboardMarkup(buttons)
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📋 Copy Name", copy_text=CopyTextButton(text=row["display_name"] or "")),
            InlineKeyboardButton("📋 Copy Password", copy_text=CopyTextButton(text=row["demo_password"] or ""))
        ],
        [
            InlineKeyboardButton("✅ APPROVE", callback_data=f"review:profile:approve:{row['id']}"),
            InlineKeyboardButton("❌ REJECT", callback_data=f"review:profile:reject:{row['id']}")
        ]
    ])


def withdrawal_review_buttons(row):
    if row["currency"] == "USDT":
        label = "📋 Copy USDT Address"
    else:
        labels = {"bKash": "📋 Copy bKash Number", "Nagad": "📋 Copy Nagad Number",
                  "Rocket": "📋 Copy Rocket Number", "Upay": "📋 Copy Upay Number"}
        label = labels.get(row["method"], "📋 Copy Payment Number")
    amount = f"{float(row['net_amount']):.2f} {row['currency']}"
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(label, copy_text=CopyTextButton(text=row["destination"] or "")),
            InlineKeyboardButton("📋 Copy Amount", copy_text=CopyTextButton(text=amount))
        ],
        [
            InlineKeyboardButton("✅ APPROVE", callback_data=f"review:withdrawal:approve:{row['id']}"),
            InlineKeyboardButton("❌ REJECT", callback_data=f"review:withdrawal:reject:{row['id']}")
        ]
    ])


async def review_action_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(query.from_user.id):
        await query.answer("Admin access only.", show_alert=True)
        return
    await query.answer()
    try:
        _, kind, action, raw_id = query.data.split(":")
        item_id = int(raw_id)
        if kind not in ("profile", "submission", "withdrawal", "facebook_demo") or action not in ("approve", "reject"):
            raise ValueError()
    except (ValueError, AttributeError):
        return

    user_id = None
    result_text = "This request has already been reviewed or was not found."
    user_text = None
    with db() as con:
        if kind == "profile":
            row = con.execute("SELECT user_id,reward_usd FROM profiles WHERE id=? AND status='pending'", (item_id,)).fetchone()
            if row:
                status = "approved" if action == "approve" else "rejected"
                changed = con.execute(
                    "UPDATE profiles SET status=?,reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",
                    (status, query.from_user.id, item_id)
                )
                if changed.rowcount == 1:
                    user_id = row["user_id"]
                    if action == "approve":
                        reward = float(row["reward_usd"] or 0)
                        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (reward, user_id))
                        apply_referral_commission(con, context, user_id, "profile", item_id, reward)
                        result_text = f"✅ Profile #{item_id} approved. {money(reward)} credited once."
                        user_text = f"Your sample profile request #{item_id} is approved. {money(reward)} has been added to your wallet."
                    else:
                        result_text = f"❌ Profile #{item_id} rejected."
                        user_text = f"Your sample profile request #{item_id} was rejected. No reward was credited."

        elif kind == "submission":
            row = con.execute(
                """SELECT s.task_id,s.user_id,t.reward_usd FROM task_submissions s
                   JOIN published_tasks t ON t.id=s.task_id
                   WHERE s.id=? AND s.status='pending'""", (item_id,)
            ).fetchone()
            if row and action == "approve":
                capacity = con.execute("""SELECT max_members,(SELECT COUNT(*) FROM task_claims WHERE task_id=? AND status='approved') AS approved_count FROM published_tasks WHERE id=?""", (row["task_id"], row["task_id"])).fetchone()
                if not capacity or capacity["approved_count"] >= capacity["max_members"]:
                    row = None
                    result_text = "❌ Task limit is already filled; submission left pending."
            if row:
                status = "approved" if action == "approve" else "rejected"
                changed = con.execute(
                    "UPDATE task_submissions SET status=?,reviewed_at=CURRENT_TIMESTAMP,reviewed_by=?,rejection_reason=? WHERE id=? AND status='pending'",
                    (status, query.from_user.id, "" if action == "approve" else "Proof was not accepted.", item_id)
                )
                if changed.rowcount == 1:
                    user_id = row["user_id"]
                    if action == "approve":
                        reward = float(row["reward_usd"])
                        con.execute("UPDATE task_claims SET status='approved' WHERE task_id=? AND user_id=?", (row["task_id"], user_id))
                        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (reward, user_id))
                        apply_referral_commission(con, context, user_id, "task", row["task_id"], reward)
                        result_text = f"✅ Submission #{item_id} approved. {money(reward)} credited."
                        user_text = f"Your task #{row['task_id']} proof was approved. {money(reward)} has been credited."
                    else:
                        con.execute("UPDATE task_claims SET status='rejected' WHERE task_id=? AND user_id=?", (row["task_id"], user_id))
                        result_text = f"❌ Submission #{item_id} rejected."
                        user_text = f"Your task #{row['task_id']} proof was rejected. Reason: Proof was not accepted."

        elif kind == "facebook_demo":
            row = con.execute("SELECT user_id,reward_usd FROM facebook_demo_requests WHERE id=? AND status='pending'", (item_id,)).fetchone()
            if row:
                status = "approved" if action == "approve" else "rejected"
                changed = con.execute(
                    "UPDATE facebook_demo_requests SET status=?,reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",
                    (status, query.from_user.id, item_id)
                )
                if changed.rowcount == 1:
                    user_id = row["user_id"]
                    if action == "approve":
                        reward = float(row["reward_usd"] or 0)
                        if reward:
                            con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (reward, user_id))
                            apply_referral_commission(con, context, user_id, "facebook_demo", item_id, reward)
                        result_text = f"Facebook sample request #{item_id} approved."
                        user_text = f"Your fictional Facebook sample request #{item_id} was approved."
                    else:
                        result_text = f"Facebook sample request #{item_id} rejected."
                        user_text = f"Your fictional Facebook sample request #{item_id} was rejected."

        elif kind == "withdrawal":
            row = con.execute(
                "SELECT user_id,amount_usd,currency,method,gross_amount,fee_amount,net_amount FROM withdrawals WHERE id=? AND status='pending'",
                (item_id,)
            ).fetchone()
            if row:
                user_id = row["user_id"]
                if action == "approve":
                    # Approval is finalized only after admin chooses no-proof or sends payment proof.
                    context.user_data["awaiting_withdrawal_proof_choice"] = item_id
                    result_text = (
                        f"Withdrawal #{item_id} is ready for confirmation.\n"
                        "Send the payment screenshot to the member, or choose NO SCREENSHOT."
                    )
                    user_text = None
                else:
                    changed = con.execute(
                        "UPDATE withdrawals SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",
                        (query.from_user.id, item_id)
                    )
                    if changed.rowcount == 1:
                        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (row["amount_usd"], user_id))
                        result_text = f"❌ Withdrawal #{item_id} rejected. Balance refunded."
                        user_text = f"❌ Your withdrawal #{item_id} was rejected. {money(row['amount_usd'])} has been refunded to your wallet."

    await query.edit_message_text(result_text)
    if kind == "withdrawal" and action == "approve" and user_text is None and context.user_data.get("awaiting_withdrawal_proof_choice") == item_id:
        await context.bot.send_message(
            chat_id=query.from_user.id,
            text=f"Withdrawal #{item_id}: choose how to confirm payment.",
            reply_markup=make_reply_keyboard([["📸 SEND SCREENSHOT PROOF"], ["❌ NO SCREENSHOT"], ["🔙 BACK"]], resize_keyboard=True)
        )
    elif user_id and user_text:
        await notify_user(context, user_id, user_text)


async def wallet_currency_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    parts = query.data.split(":")
    if query.data == "wallet:withdraw":
        context.user_data.clear()
        context.user_data["withdraw_step"] = "method"
        await reply_to_context(query.message, "Choose withdrawal method:", reply_markup=make_reply_keyboard([["₮ USDT WITHDRAW", "🇧🇩 BANGLADESH WITHDRAW"], ["🔙 BACK"]], resize_keyboard=True))
        return
    if query.data == "wallet_currency:back":
        context.user_data.pop("awaiting_wallet_country", None)
        context.user_data.pop("wallet_currency_options", None)
        await query.edit_message_text("Currency selection cancelled.")
        await reply_to_context(query.message, await wallet_text(uid, query.from_user), reply_markup=wallet_keyboard(uid))
        return
    if len(parts) == 2 and parts[1] == "search":
        context.user_data["awaiting_wallet_country"] = True
        await reply_to_context(query.message, "🔎 Search Currency\nSend your country name (for example: Bangladesh, Pakistan, India):", reply_markup=BACK)
        return
    if len(parts) == 4 and parts[1] == "pick":
        item = context.user_data.get("wallet_currency_options", {}).get(f"{parts[2]}:{parts[3]}")
        if not item:
            await reply_to_context(query.message, "Please search for the country again from Wallet.")
            return
        with db() as con:
            con.execute("UPDATE users SET currency_country=?,currency_code=?,currency_symbol=? WHERE user_id=?", (item["country"],item["currency_code"],item["symbol"],uid))
        context.user_data.pop("wallet_currency_options", None)
        await query.edit_message_text(f"✅ Currency updated: {item['country']} — {item['currency_name']} ({item['currency_code']})")
        await reply_to_context(query.message, await wallet_text(uid, query.from_user), reply_markup=wallet_keyboard(uid))

async def bot_update_ack_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    version = query.data.split(":", 1)[1]
    with db() as con:
        exists = con.execute("SELECT 1 FROM bot_updates WHERE version=?", (version,)).fetchone()
        if not exists:
            await query.edit_message_text("This update is no longer available.")
            return
        con.execute("INSERT OR IGNORE INTO bot_update_acks(user_id,version) VALUES(?,?)", (uid, version))
    await query.edit_message_text(
        f"✅ Update {version} has been confirmed as complete. You can now use the bot menu."
    )


async def reply_to_context(message, text, **kwargs):
    """Send ordinary Telegram messages with lightweight, copy-friendly typography."""
    kwargs.pop("do_quote", None)
    kwargs.setdefault("parse_mode", "HTML")

    # Keep the original wording and line order. Telegram does not support
    # arbitrary text colours, so use supported emphasis and tap-to-copy code
    # entities only for useful identifiers/credentials.
    lines = escape(str(text)).split("\n")
    styled_lines = []
    copy_labels = re.compile(
        r"^(?:profile\s*code|demo\s*password|password|user\s*id|"
        r"order\s*id|request\s*id|transaction\s*id|reference|"
        r"gift\s*card\s*code|code|email)\s*:",
        re.IGNORECASE,
    )
    first_content_line = True
    for line in lines:
        if not line.strip():
            styled_lines.append(line)
            continue

        # Emphasize a short opening title without changing its text.
        if first_content_line:
            first_content_line = False
            if len(line) <= 72:
                line = f"<b>{line}</b>"

        label_match = re.match(r"^([^:]{1,36}:)(.*)$", line)
        if label_match:
            label, value = label_match.groups()
            line = f"<b>{label}</b>{value}"
            if copy_labels.match(escape(label)) and value.strip():
                raw_value = value.strip()
                if len(raw_value) <= 100 and not raw_value.startswith("<"):
                    line = f"<b>{label}</b> <code>{raw_value}</code>"
        styled_lines.append(line)

    # Preserve the bot's existing Telegram quote presentation; only style text inside it.
    formatted_text = "\n".join(styled_lines)
    return await message.reply_text(f"<blockquote>{formatted_text}</blockquote>", **kwargs)


async def reply_to_menu(update: Update, text, **kwargs):
    return await reply_to_context(update.message, text, **kwargs)


async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Only the bot's own menu actions are understood; START resets the flow.
    if update.message and (update.message.text or "").strip().upper() in ("▶️ START", "START", "/START"):
        await start(update, context)
        return
    # Ignore non-user updates (for example channel/service updates) safely.
    if update.effective_user is None or update.message is None:
        return
    remember_user(update)
    msg = (update.message.text or "").strip()
    # Translate emoji-decorated button captions back to their original command.
    msg = _BUTTON_ORIGINAL_TEXT.get(msg, msg)
    uid = update.effective_user.id

    if msg in ("✅ I HAVE JOINED — VERIFY", "✅ আমি জয়েন করেছি — চেক করুন"):
        if await is_channel_member(context.bot, uid, force_refresh=True):
            await animate_membership_verification(update.message)
            await process_referral_join_bonus(context, uid)
            with db() as con:
                row = con.execute("SELECT language FROM users WHERE user_id=?", (uid,)).fetchone()
            if not row or not row["language"]:
                await language_prompt(update)
            else:
                lang = user_language(uid)
                price = float(setting("new_mail_price", "0.17").strip() or 0.17)
                welcome = bot_text("welcome", lang, new_mail_price=money(price))
                await reply_to_menu(update, LANGUAGE_TEXT[lang]["verified"] + "\n\n" + welcome, reply_markup=main_menu(update.effective_user.id))
        else:
            await reply_to_menu(update, language_text(uid, "not_joined"), reply_markup=JOIN_GATE)
        return

    if not await is_channel_member(context.bot, uid):
        if msg == "📢 JOIN CHANNEL":
            await context.bot.send_message(chat_id=uid, text=CHANNEL_URL)
            await reply_to_menu(update, language_text(uid, "join"), reply_markup=JOIN_GATE)
            return
        await reply_to_menu(update, language_text(uid, "join"), reply_markup=JOIN_GATE)
        return

    msg = canonical_menu_message(msg, user_language(uid))

    # Route the OLD MAIL submit button before any other menu handlers.
    # This also accepts the plain-text caption if Telegram strips the emoji.
    if msg.strip() in ("📩 SUBMIT OLD MAIL", "SUBMIT OLD MAIL"):
        context.user_data.pop("old_mail_intro", None)
        context.user_data["old_mail_step"] = "email"
        context.user_data["old_mail_data"] = {}
        await reply_to_menu(
            update,
            "Please send a fictional simple mail ID (not a real Gmail address).",
            reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]])
        )
        return

    # OLD MAIL uses a separate fictional-only submission flow. Never request real
    # Gmail passwords, authenticator codes, or security screenshots.
    if context.user_data.get("old_mail_intro") and msg in ("🔙 CANCEL", "❌ CANCEL", "CANCEL"):
        context.user_data.pop("old_mail_intro", None)
        await reply_to_menu(update, "OLD MAIL menu closed.", reply_markup=profile_menu(uid))
        return
    old_step = context.user_data.get("old_mail_step")
    if old_step:
        if msg in ("🔙 BACK", "BACK"):
            data = context.user_data.setdefault("old_mail_data", {})
            previous = {"email": "intro", "password": "email", "age": "password", "twofa": "age", "twofa_choice": "twofa", "twofa_demo_code": "twofa_choice", "twofa_sample_preview": "twofa_choice", "twofa_screenshot_upload": "twofa_choice", "twofa_screenshot_received": "twofa_screenshot_upload", "confirm": "twofa_choice"}.get(old_step)
            if previous == "intro":
                context.user_data.pop("old_mail_step", None)
                context.user_data["old_mail_intro"] = True
                reward = float(setting("old_mail_price", "0.30").strip() or "0.30")
                await reply_to_menu(update, f"📂 OLD MAIL\nChoose age: ONE MONTH or TWO MONTHS\nReward per simple profile: {money(reward)}", reply_markup=make_reply_keyboard([["📩 SUBMIT OLD MAIL"], ["🔙 CANCEL"]]))
            elif previous is None:
                context.user_data.pop("old_mail_step", None)
                context.user_data.pop("old_mail_data", None)
                await reply_to_menu(update, "OLD MAIL submission cancelled.", reply_markup=profile_menu(uid))
            else:
                context.user_data["old_mail_step"] = previous
                if previous == "email":
                    prompt, keyboard = "Please send an email address for this simple record.", [["🔙 BACK", "❌ CANCEL"]]
                elif previous == "password":
                    prompt, keyboard = "Please enter a fictional simple password only (never use an actual account password).", [["🔙 BACK", "❌ CANCEL"]]
                elif previous == "age":
                    prompt, keyboard = "Choose the simple profile age:", [["ONE MONTH", "TWO MONTHS"], ["🔙 BACK", "❌ CANCEL"]]
                elif previous == "twofa_choice":
                    prompt, keyboard = "2FA SIMPLE OPTIONS\\nChoose SEND SCREENSHOT or ENTER SIMPLE AUTHENTICATOR CODE. Never send real account-security information.", [["📎 SEND SCREENSHOT"], ["🔐 ENTER SIMPLE AUTHENTICATOR CODE"], ["🔙 BACK", "❌ CANCEL"]]
                elif previous == "twofa_screenshot_upload":
                    prompt, keyboard = "📎 SEND SCREENSHOT\\nUpload only a fictional simple image with all personal and security information removed. Do not send real Gmail, authenticator, QR, OTP, recovery-code, or password screens.", [["🔙 BACK", "❌ CANCEL"]]
                else:
                    prompt, keyboard = "Is 2FA enabled on this fictional simple profile?", [["YES", "NO"], ["🔙 BACK", "❌ CANCEL"]]
                await reply_to_menu(update, prompt, reply_markup=make_reply_keyboard(keyboard))
            return
        if msg in ("❌ CANCEL", "CANCEL"):
            context.user_data.pop("old_mail_step", None)
            context.user_data.pop("old_mail_data", None)
            await reply_to_menu(update, "OLD MAIL submission cancelled.", reply_markup=profile_menu(uid))
            return
        data = context.user_data.setdefault("old_mail_data", {})
        if old_step == "email":
            email = msg.strip().lower()
            if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]{2,}", email):
                await reply_to_menu(update, "Please enter a valid email address.", reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]]))
                return
            data["email"] = email
            context.user_data["old_mail_step"] = "password"
            await reply_to_menu(update, "Please enter a fictional simple password only. Never use an actual Gmail password.", reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]]))
            return
        if old_step == "password":
            demo_password_input = msg.strip()
            if len(demo_password_input) < 6 or len(demo_password_input) > 64:
                await reply_to_menu(update, "Simple password must be 6–64 characters. Use fictional text only.", reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]]))
                return
            data["demo_password"] = demo_password_input
            context.user_data["old_mail_step"] = "age"
            await reply_to_menu(update, "Choose the simple profile age:", reply_markup=make_reply_keyboard([["ONE MONTH", "TWO MONTHS"], ["🔙 BACK", "❌ CANCEL"]]))
            return
        if old_step == "age":
            age_choice = msg.strip().upper()
            if age_choice not in ("ONE MONTH", "TWO MONTHS"):
                await reply_to_menu(update, "Choose ONE MONTH or TWO MONTHS.", reply_markup=make_reply_keyboard([["ONE MONTH", "TWO MONTHS"], ["🔙 BACK", "❌ CANCEL"]]))
                return
            data["age_days"] = 30 if age_choice == "ONE MONTH" else 60
            data["age_label"] = age_choice
            context.user_data["old_mail_step"] = "twofa"
            await reply_to_menu(update, "Is 2FA enabled on this fictional simple profile?", reply_markup=make_reply_keyboard([["YES", "NO"], ["🔙 BACK", "❌ CANCEL"]]))
            return
        if old_step == "twofa":
            if msg.upper() not in ("YES", "NO"):
                await reply_to_menu(update, "Choose YES or NO.", reply_markup=make_reply_keyboard([["YES", "NO"], ["🔙 BACK", "❌ CANCEL"]]))
                return
            data["twofa"] = msg.upper() == "YES"
            if data["twofa"]:
                context.user_data["old_mail_step"] = "twofa_choice"
                await reply_to_menu(
                    update,
                    "2FA SIMPLE OPTIONS\nChoose one option below. Only fictional simple information is accepted. Never send a real authenticator code, QR code, recovery code, or account-security screenshot.",
                    reply_markup=make_reply_keyboard([
                        ["📎 SEND SCREENSHOT"],
                        ["🔐 ENTER SIMPLE AUTHENTICATOR CODE"],
                        ["🔙 BACK", "❌ CANCEL"]
                    ])
                )
                return
            data["demo_code"] = ""
            context.user_data["old_mail_step"] = "confirm"
            await reply_to_menu(update, f"OLD MAIL SIMPLE SUMMARY\nEmail: {data['email']}\nAge: {data.get('age_label', str(data['age_days']) + ' days')}\n2FA: NO\nReward: {money(float(setting('old_mail_price', '0.30').strip() or '0.30'))}\n\nPress SUBMIT ORDER to finish.", reply_markup=make_reply_keyboard([["✅ SUBMIT TO ADMIN"], ["🔙 BACK", "❌ CANCEL"]]))
            return
        elif old_step == "twofa_choice":
            if msg in ("📎 SEND SCREENSHOT", "SEND SCREENSHOT", "🖼️ SEND SAMPLE SCREENSHOT", "SEND SAMPLE SCREENSHOT"):
                data["twofa_method"] = "USER-UPLOADED FICTIONAL DEMO SCREENSHOT"
                data["demo_code"] = ""
                context.user_data["old_mail_step"] = "twofa_screenshot_upload"
                await reply_to_menu(
                    update,
                    "📎 SEND SCREENSHOT\nPlease upload one fictional simple screenshot from your Gallery or Files. Before sending, hide or remove all personal information. Do not upload a real Gmail page, authenticator screen, QR code, OTP, recovery code, password, or account-security details. Only a made-up sample image with no real account information is accepted.",
                    reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]])
                )
                return
            if msg in ("🔐 ENTER SIMPLE AUTHENTICATOR CODE", "ENTER SIMPLE AUTHENTICATOR CODE"):
                data["twofa_method"] = "SIMPLE AUTHENTICATOR CODE"
                context.user_data["old_mail_step"] = "twofa_demo_code"
                await reply_to_menu(
                    update,
                    "Please send your simple reference text (maximum 50 characters). Do not send a real authenticator OTP, security token, or account code.",
                    reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]])
                )
                return
            await reply_to_menu(update, "Choose SEND SCREENSHOT or ENTER SIMPLE AUTHENTICATOR CODE.", reply_markup=make_reply_keyboard([
                ["📎 SEND SCREENSHOT"], ["🔐 ENTER SIMPLE AUTHENTICATOR CODE"], ["🔙 BACK", "❌ CANCEL"]
            ]))
            return
        elif old_step == "twofa_demo_code":
            demo_reference = msg.strip()
            if not demo_reference:
                await reply_to_menu(
                    update,
                    "Please send your simple reference text (maximum 50 characters).",
                    reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]])
                )
                return
            if len(demo_reference) > 50:
                await reply_to_menu(
                    update,
                    "That simple reference is too long. Maximum length is 50 characters.",
                    reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]])
                )
                return
            if demo_reference.isdigit() and 6 <= len(demo_reference) <= 8:
                await reply_to_menu(
                    update,
                    "Numeric OTP-style codes are not accepted. Send fictional simple reference text only.",
                    reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]])
                )
                return
            data["demo_code"] = demo_reference
            data["twofa_confirmation"] = "demo_reference_received"
            context.user_data["old_mail_step"] = "confirm"
            await reply_to_menu(
                update,
                f"OLD MAIL SUMMARY\nEmail: {data['email']}\nAge: {data['age_days']} days\n2FA: YES\nMethod: SIMPLE REFERENCE TEXT\nDemo Reference: {demo_reference}\nReward: {money(float(setting('old_mail_price', '0.30').strip() or '0.30'))}\n\nPress SUBMIT TO ADMIN to finish.",
                reply_markup=make_reply_keyboard([["✅ SUBMIT TO ADMIN"], ["🔙 BACK", "❌ CANCEL"]])
            )
            return
        elif old_step == "twofa_screenshot_received":
            if msg not in ("✅ USE UPLOADED SCREENSHOT", "USE UPLOADED SCREENSHOT"):
                await reply_to_menu(update, "Press USE UPLOADED SCREENSHOT to continue, or go BACK.", reply_markup=make_reply_keyboard([["✅ USE UPLOADED SCREENSHOT"], ["🔙 BACK", "❌ CANCEL"]]))
                return
            data["twofa_confirmation"] = "user_uploaded_demo_screenshot"
            context.user_data["old_mail_step"] = "confirm"
            await reply_to_menu(
                update,
                f"OLD MAIL SUMMARY\nEmail: {data['email']}\nAge: {data['age_days']} days\n2FA: YES\nMethod: USER-UPLOADED DEMO SCREENSHOT\nScreenshot: RECEIVED\nReward: {money(float(setting('old_mail_price', '0.30').strip() or '0.30'))}\n\nPress SUBMIT TO ADMIN to finish.",
                reply_markup=make_reply_keyboard([["✅ SUBMIT TO ADMIN"], ["🔙 BACK", "❌ CANCEL"]])
            )
            return
        elif old_step == "twofa_sample_preview":
            if msg not in ("✅ USE SAMPLE PREVIEW", "USE SAMPLE PREVIEW"):
                await reply_to_menu(update, "Press USE SAMPLE PREVIEW or go BACK. Do not upload real account or authenticator screenshots.", reply_markup=make_reply_keyboard([["✅ USE SAMPLE PREVIEW"], ["🔙 BACK", "❌ CANCEL"]]))
                return
            data["twofa_confirmation"] = "built_in_sample_preview"
            context.user_data["old_mail_step"] = "confirm"
            await reply_to_menu(
                update,
                f"OLD MAIL SUMMARY\nEmail: {data['email']}\nAge: {data['age_days']} days\n2FA: YES\nMethod: SAMPLE SCREENSHOT PREVIEW\nScreenshot: BUILT-IN DEMO PREVIEW\nReward: {money(float(setting('old_mail_price', '0.30').strip() or '0.30'))}\n\nPress SUBMIT TO ADMIN to finish.",
                reply_markup=make_reply_keyboard([["✅ SUBMIT TO ADMIN"], ["🔙 BACK", "❌ CANCEL"]])
            )
            return
        elif old_step == "confirm":
            if msg not in ("✅ SUBMIT TO ADMIN", "SUBMIT TO ADMIN", "✅ SUBMIT ORDER", "SUBMIT ORDER"):
                await reply_to_menu(update, "Press SUBMIT TO ADMIN to finish, or BACK to edit.", reply_markup=make_reply_keyboard([["✅ SUBMIT TO ADMIN"], ["🔙 BACK", "❌ CANCEL"]]))
                return
        # Finalize only after the safe demo fields are complete.
        reward = float(setting("old_mail_price", "0.30").strip() or "0.30")
        demo_password = data.get("demo_password") or demo_profile_password()
        profile_code = "SMV-" + secrets.token_hex(4).upper()
        with db() as con:
            cur = con.execute(
                "INSERT INTO profiles(user_id,profile_code,display_name,profile_type,birth_date,demo_email,demo_password,reward_usd,old_mail_age_days,old_mail_twofa_enabled,old_mail_demo_code,old_mail_demo_screenshot_file_id,old_mail_demo_screenshot_type) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid, profile_code, data["email"].split("@")[0], "OLD MAIL", fake_birth_date(), data["email"], demo_password, reward, data["age_days"], 1 if data.get("twofa") else 0, data.get("demo_code", ""), data.get("demo_screenshot_file_id", ""), data.get("demo_screenshot_type", ""))
            )
            order_id = cur.lastrowid
        sender = update.effective_user
        sender_name = sender.full_name or "Not set"
        sender_username = f"@{sender.username}" if sender.username else "Not set"
        age_label = data.get("age_label", f"{data['age_days']} days")
        admin_text = (
            "📂 OLD MAIL — SIMPLE ORDER\n\n"
            f"Submitted By: {sender_name}\n"
            f"Telegram Username: {sender_username}\n"
            f"Gmail: {data['email']}\n"
            f"DEMO Password: {demo_password}\n"
            f"Age: {age_label}\n"
            f"2FA: {'YES' if data.get('twofa') else 'NO'}\n"
            f"2FA Method: {data.get('twofa_method') or 'N/A'}\n"
            f"Demo Code: {data.get('demo_code') or 'N/A'}\n"
            f"Reward: {money(reward)}\nProfile code: {profile_code}\nOrder ID: #{order_id}\nUser ID: {uid}"
        )
        with db() as con:
            admin_row = con.execute("SELECT id,display_name,demo_password,demo_email,profile_type,old_mail_demo_code,old_mail_demo_screenshot_file_id,old_mail_demo_screenshot_type FROM profiles WHERE id=?", (order_id,)).fetchone()
        for admin_id in ADMIN_IDS:
            try:
                screenshot_id = data.get("demo_screenshot_file_id")
                screenshot_type = data.get("demo_screenshot_type")
                if screenshot_id and screenshot_type == "photo":
                    await context.bot.send_photo(chat_id=admin_id, photo=screenshot_id, caption=admin_text[:1000], reply_markup=profile_review_buttons(admin_row))
                elif screenshot_id and screenshot_type == "document":
                    await context.bot.send_document(chat_id=admin_id, document=screenshot_id, caption=admin_text[:1000], reply_markup=profile_review_buttons(admin_row))
                else:
                    await context.bot.send_message(chat_id=admin_id, text=admin_text, reply_markup=profile_review_buttons(admin_row))
            except Exception:
                log.exception("Could not notify admin about OLD MAIL simple order #%s", order_id)
        context.user_data.pop("old_mail_step", None)
        context.user_data.pop("old_mail_intro", None)
        context.user_data.pop("old_mail_data", None)
        await reply_to_menu(update, f"✅ Your OLD MAIL simple order has been submitted to Admin.\nOrder ID: #{order_id}", reply_markup=profile_menu(uid))
        return

    # Unified reward-rate editor. All member rewards are stored and credited in USD.
    if is_admin(uid) and msg in ("💱 EDIT RATE", "EDIT RATE"):
        context.user_data.pop("admin_edit_rate_category", None)
        context.user_data["admin_edit_rate_step"] = "category"
        await reply_to_menu(update, "💱 EDIT RATE\nChoose a supported reward category:",
            reply_markup=make_reply_keyboard([
                ["🆕 NEW MAIL", "📂 OLD MAIL"],
                ["🗓️ 7 DAYS REPORT"],
                ["📘 FACEBOOK SAMPLE COOKIES"],
                ["🔙 BACK"]
            ], resize_keyboard=True))
        return

    rate_step = context.user_data.get("admin_edit_rate_step")
    if is_admin(uid) and rate_step:
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.pop("admin_edit_rate_step", None)
            context.user_data.pop("admin_edit_rate_category", None)
            context.user_data.pop("admin_edit_rate_currency", None)
            await reply_to_menu(update, "Rate editing cancelled.", reply_markup=ADMIN_MENU)
            return
        categories = {
            "🆕 NEW MAIL": ("NEW MAIL", "new_mail_price"),
            "NEW MAIL": ("NEW MAIL", "new_mail_price"),
            "📂 OLD MAIL": ("OLD MAIL", "old_mail_price"),
            "OLD MAIL": ("OLD MAIL", "old_mail_price"),
            "🗓️ 7 DAYS REPORT": ("7 DAYS REPORT", "seven_days_report_price"),
            "7 DAYS REPORT": ("7 DAYS REPORT", "seven_days_report_price"),
            "📘 FACEBOOK SAMPLE COOKIES": ("FACEBOOK SAMPLE COOKIES", "facebook_cookie_price"),
            "FACEBOOK SAMPLE COOKIES": ("FACEBOOK SAMPLE COOKIES", "facebook_cookie_price"),
        }
        if rate_step == "category":
            selected = categories.get(msg)
            if not selected:
                await reply_to_menu(update, "Choose NEW MAIL, OLD MAIL, 7 DAYS REPORT, or FACEBOOK SAMPLE COOKIES.", reply_markup=BACK)
                return
            title, key = selected
            context.user_data["admin_edit_rate_category"] = (title, key)
            context.user_data["admin_edit_rate_step"] = "currency"
            default = "0.30" if key == "old_mail_price" else ("0.17" if key != "facebook_cookie_price" else "0.00")
            current_usd = float(setting(key, default) or 0)
            await reply_to_menu(update,
                f"{title}\nCurrent reward: {money(current_usd)} USD\nChoose how to enter the new rate:",
                reply_markup=make_reply_keyboard([["🇺🇸 USD ($)", "🇧🇩 BDT (৳)"], ["🔙 BACK"]], resize_keyboard=True))
            return
        if rate_step == "currency":
            if msg in ("🇺🇸 USD ($)", "USD", "USD ($)"):
                currency = "USD"
            elif msg in ("🇧🇩 BDT (৳)", "BDT", "BDT (৳)"):
                currency = "BDT"
            else:
                await reply_to_menu(update, "Choose USD ($) or BDT (৳).", reply_markup=BACK)
                return
            context.user_data["admin_edit_rate_currency"] = currency
            context.user_data["admin_edit_rate_step"] = "amount"
            rate = current_usd_rate()
            prompt = (f"Send the new amount in {currency}.\n"
                      + (f"Conversion rate: 1 USD = ৳{rate:g}; the equivalent USD reward will be saved." if currency == "BDT" else "This USD amount will be saved directly.")
                      + "\nSend 0 to disable this reward.")
            await reply_to_menu(update, prompt, reply_markup=BACK)
            return
        if rate_step == "amount":
            try:
                amount = float(msg.replace(",", "").strip())
                if amount != amount or amount in (float("inf"), float("-inf")) or amount < 0 or amount > 10000000:
                    raise ValueError()
            except ValueError:
                await reply_to_menu(update, "Enter a valid amount from 0 to 10,000,000.", reply_markup=BACK)
                return
            title, key = context.user_data["admin_edit_rate_category"]
            currency = context.user_data.get("admin_edit_rate_currency", "USD")
            usd_amount = round(amount / current_usd_rate(), 6) if currency == "BDT" else round(amount, 6)
            set_setting(key, usd_amount)
            set_setting(f"{key}_input_currency", currency)
            set_setting(f"{key}_input_amount", amount)
            context.user_data.pop("admin_edit_rate_step", None)
            context.user_data.pop("admin_edit_rate_category", None)
            context.user_data.pop("admin_edit_rate_currency", None)
            entered = f"৳{amount:,.2f} BDT" if currency == "BDT" else f"${amount:,.2f} USD"
            await reply_to_menu(update,
                f"✅ {title} reward updated.\nAdmin input: {entered}\nMember reward: {money(usd_amount)} USD.\n"
                "New submissions will use this USD-equivalent reward; existing pending requests keep their saved amount.",
                reply_markup=ADMIN_MENU)
            return

    # Admin controls for referral join bonus and ongoing earning commission.
    if is_admin(uid) and msg in ("👥 REFERRAL SETTINGS", "REFERRAL SETTINGS"):
        context.user_data.pop("admin_referral_setting_step", None)
        await reply_to_menu(
            update,
            "👥 REFERRAL SETTINGS\n\n"
            f"Per-referral join bonus: ৳{float(setting('referral_bonus_bdt', '1')):g}\n"
            f"Referral commission: {float(setting('referral_commission_percent', '2')):g}%\n\n"
            "The fixed bonus is credited when an invited member completes channel verification. "
            "The percentage commission is calculated from that member's approved task/profile rewards.",
            reply_markup=make_reply_keyboard([
                ["💵 PER REFERRAL BONUS"],
                ["📊 REFERRAL COMMISSION"],
                ["🔙 BACK"]
            ], resize_keyboard=True)
        )
        return

    if is_admin(uid) and msg in ("💵 PER REFERRAL BONUS", "PER REFERRAL BONUS"):
        context.user_data["admin_referral_setting_step"] = "bonus"
        await reply_to_menu(
            update,
            f"Current per-referral bonus: ৳{float(setting('referral_bonus_bdt', '1')):g}\n"
            "Send the new bonus amount in BDT. Send 0 to disable this bonus.",
            reply_markup=BACK
        )
        return

    if is_admin(uid) and msg in ("📊 REFERRAL COMMISSION", "REFERRAL COMMISSION"):
        context.user_data["admin_referral_setting_step"] = "commission"
        await reply_to_menu(
            update,
            f"Current referral commission: {float(setting('referral_commission_percent', '2')):g}%\n"
            "Send the new commission percentage (0–100). Send 0 to disable commission.",
            reply_markup=BACK
        )
        return

    referral_setting_step = context.user_data.get("admin_referral_setting_step")
    if is_admin(uid) and referral_setting_step:
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.pop("admin_referral_setting_step", None)
            await reply_to_menu(update, "Referral settings update cancelled.", reply_markup=ADMIN_MENU)
            return
        try:
            value = float(msg.replace(",", "."))
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError()
            if referral_setting_step == "bonus":
                if value < 0 or value > 1000000:
                    raise ValueError()
                set_setting("referral_bonus_bdt", value)
                result_text = f"Per-referral bonus updated: ৳{value:g}"
            else:
                if value < 0 or value > 100:
                    raise ValueError()
                set_setting("referral_commission_percent", value)
                result_text = f"Referral commission updated: {value:g}%"
        except ValueError:
            limit = "0 or more BDT (maximum 1,000,000)" if referral_setting_step == "bonus" else "a percentage from 0 to 100"
            await reply_to_menu(update, f"Invalid value. Please send {limit}.", reply_markup=BACK)
            return
        context.user_data.pop("admin_referral_setting_step", None)
        await reply_to_menu(
            update,
            "✅ " + result_text + "\n\n"
            f"Current per-referral bonus: ৳{float(setting('referral_bonus_bdt', '1')):g}\n"
            f"Current referral commission: {float(setting('referral_commission_percent', '2')):g}%",
            reply_markup=make_reply_keyboard([
                ["💵 PER REFERRAL BONUS"],
                ["📊 REFERRAL COMMISSION"],
                ["🔙 BACK"]
            ], resize_keyboard=True)
        )
        return
    if msg in ("CREATE MAIL", "✉️ CREATE MAIL"):
        context.user_data["profile_menu_active"] = True
        context.user_data["claim_task_child_open"] = True
    if msg in ("TASKS", "CREATE FACEBOOK ACCOUNT"):
        context.user_data["claim_task_child_open"] = True
    profile_category_choice = context.user_data.get("profile_menu_active") and msg in (
        "🆕 NEW MAIL", "NEW MAIL", "📂 OLD MAIL", "OLD MAIL",
        "🗓️ 7 DAYS REPORT", "7 DAYS REPORT"
    )
    if msg not in ("CLAIM TASK", "CREATE MAIL", "✉️ CREATE MAIL", "TASKS", "CREATE FACEBOOK ACCOUNT", "BACK", "🔙 BACK") and not profile_category_choice:
        context.user_data.pop("complete_task_menu_open", None)
        context.user_data.pop("claim_task_child_open", None)
        context.user_data.pop("profile_menu_active", None)
    if msg == "CLAIM TASK":
        context.user_data["complete_task_menu_open"] = True
        context.user_data.pop("claim_task_child_open", None)
        await reply_to_menu(update, "Claim Task — choose an option:", reply_markup=complete_task_menu(uid))
        return


    if is_admin(uid) and msg in ("✅ APPROVE", "APPROVE"):
        context.user_data.pop("approval_kind", None)
        context.user_data.pop("approval_waiting_order_id", None)
        await reply_to_menu(update, 
            "✅ APPROVE\nChoose a category:",
            reply_markup=make_reply_keyboard([["📧 GMAIL", "🍪 COOKIES"], ["🔙 BACK"]], resize_keyboard=True)
        )
        return

    if is_admin(uid) and msg in ("📧 GMAIL", "GMAIL"):
        context.user_data["approval_menu_active"] = True
        await reply_to_menu(update, 
            "📧 GMAIL APPROVAL\nChoose mail type:",
            reply_markup=make_reply_keyboard([["🆕 NEW MAIL", "📂 OLD MAIL"], ["🗓️ 7 DAYS REPORT"], ["🔙 BACK"]], resize_keyboard=True)
        )
        return

    if is_admin(uid) and context.user_data.get("approval_menu_active") and msg in ("🆕 NEW MAIL", "📂 OLD MAIL", "🗓️ 7 DAYS REPORT") and context.user_data.get("approval_kind") is None:
        context.user_data["approval_kind"] = {"🆕 NEW MAIL": "new", "📂 OLD MAIL": "old", "🗓️ 7 DAYS REPORT": "seven"}[msg]
        context.user_data["approval_waiting_order_id"] = True
        await reply_to_menu(update, "Send the Order ID (Create Number) to review:", reply_markup=BACK)
        return

    if is_admin(uid) and msg in ("🍪 COOKIES", "COOKIES", "📘 FACEBOOK SAMPLE", "FACEBOOK SAMPLE"):
        context.user_data["approval_kind"] = "facebook_demo"
        context.user_data["approval_waiting_order_id"] = True
        await reply_to_menu(update, "Send the member's sample UID to review the matching pending request:", reply_markup=BACK)
        return

    if is_admin(uid) and context.user_data.get("approval_waiting_order_id"):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.pop("approval_waiting_order_id", None)
            context.user_data.pop("approval_kind", None)
            context.user_data.pop("approval_menu_active", None)
            await reply_to_menu(update, "Approval search cancelled.", reply_markup=ADMIN_MENU)
            return
        kind = context.user_data.get("approval_kind")
        if kind == "facebook_demo":
            search_value = msg.strip()
            if not re.fullmatch(r"[A-Za-z0-9]{1,64}", search_value):
                await reply_to_menu(update, "Send a numeric Request ID / User ID or an alphanumeric sample UID, then press BACK to cancel.", reply_markup=BACK)
                return
            context.user_data.pop("approval_waiting_order_id", None)
            context.user_data.pop("approval_menu_active", None)
            with db() as con:
                if search_value.isdigit():
                    rows = con.execute("""
                        SELECT id,user_id,demo_uid,demo_full_code,reward_usd,status,created_at
                        FROM facebook_demo_requests
                        WHERE status='pending' AND (id=? OR user_id=? OR demo_uid=? COLLATE NOCASE)
                        ORDER BY created_at ASC LIMIT 100
                    """, (int(search_value), int(search_value), search_value)).fetchall()
                else:
                    rows = con.execute("""
                        SELECT id,user_id,demo_uid,demo_full_code,reward_usd,status,created_at
                        FROM facebook_demo_requests
                        WHERE demo_uid=? COLLATE NOCASE AND status='pending'
                        ORDER BY created_at ASC LIMIT 100
                    """, (search_value,)).fetchall()
            if rows:
                for row in rows:
                    await reply_to_menu(update,
                        f"🍪 PENDING FACEBOOK REQUEST #{row['id']}\nTelegram User ID: {row['user_id']}\nSample UID: {row['demo_uid']}\nStatus: PENDING\nCreated: {row['created_at']}\nReward: {money(row['reward_usd'])}\nSAMPLE DATA ONLY — NO REAL COOKIES OR SESSIONS.",
                        reply_markup=facebook_demo_review_buttons(row)
                    )
            else:
                await reply_to_menu(update, f"No pending Facebook request found for {search_value}.", reply_markup=ADMIN_MENU)
            return
        try:
            order_id = int(msg)
            if order_id <= 0:
                raise ValueError
        except ValueError:
            await reply_to_menu(update, "Invalid Order ID. Send numbers only, or press BACK.", reply_markup=BACK)
            return
        context.user_data.pop("approval_waiting_order_id", None)
        context.user_data.pop("approval_menu_active", None)
        if kind in ("new", "old", "seven"):
            category = {"new": "NEW MAIL", "old": "OLD MAIL", "seven": "7 DAYS REPORT"}[kind]
            with db() as con:
                row = con.execute("""
                    SELECT id,user_id,profile_type,display_name,demo_password,reward_usd,created_at
                    FROM profiles WHERE id=? AND status='pending' AND UPPER(profile_type)=?
                """, (order_id, category)).fetchone()
            if row:
                await reply_to_menu(update,
                    f"📧 {category} ORDER #{row['id']}\nUser ID: {row['user_id']}\nType: {row['profile_type']}\nName: {row['display_name']}\nCreated: {row['created_at']}\nPassword: {row['demo_password'] or 'N/A'}\nFictional sample record only.",
                    reply_markup=profile_review_buttons(row)
                )
            else:
                await reply_to_menu(update, f"No pending {category} order found with ID #{order_id}.", reply_markup=ADMIN_MENU)
            return

    # Admin wallet adjustment menu: choose action, then send "USER_ID AMOUNT".
    if is_admin(uid) and msg in ("💰 USER BALANCE", "USER BALANCE"):
        context.user_data.pop("wallet_adjustment_action", None)
        await reply_to_menu(update, 
            "💰 USER BALANCE\nChoose an action:",
            reply_markup=make_reply_keyboard([["➕ ADD BALANCE", "➖ MINUS BALANCE"], ["🔙 BACK"]], resize_keyboard=True)
        )
        return
    if is_admin(uid) and msg in ("➕ ADD BALANCE", "ADD BALANCE"):
        context.user_data["wallet_adjustment_action"] = "ADD"
        await reply_to_menu(update, "Send User ID and amount in one message, separated by a space.\nExample: 123456789 2.50", reply_markup=BACK)
        return
    if is_admin(uid) and msg in ("➖ MINUS BALANCE", "MINUS BALANCE"):
        context.user_data["wallet_adjustment_action"] = "MINUS"
        await reply_to_menu(update, "Send User ID and amount in one message, separated by a space.\nExample: 123456789 1.25", reply_markup=BACK)
        return
    wallet_action = context.user_data.get("wallet_adjustment_action")
    if wallet_action and is_admin(uid):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.pop("wallet_adjustment_action", None)
            await reply_to_menu(update, "Balance update cancelled.", reply_markup=ADMIN_MENU)
            return
        parts = msg.replace(",", "").split()
        try:
            if len(parts) != 2:
                raise ValueError()
            target_user_id = int(parts[0])
            amount = round(float(parts[1]), 2)
            if target_user_id <= 0 or amount <= 0 or amount > 1000000:
                raise ValueError()
        except ValueError:
            await reply_to_menu(update, "Invalid format. Send: USER_ID AMOUNT\nExample: 123456789 2.50", reply_markup=BACK)
            return
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            member = con.execute("SELECT balance_usd FROM users WHERE user_id=?", (target_user_id,)).fetchone()
            if not member:
                outcome = "NOT_FOUND"
            else:
                before = round(float(member["balance_usd"] or 0), 2)
                if wallet_action == "MINUS" and amount > before:
                    outcome = "INSUFFICIENT"
                else:
                    after = round(before + amount if wallet_action == "ADD" else before - amount, 2)
                    con.execute("UPDATE users SET balance_usd=? WHERE user_id=?", (after, target_user_id))
                    con.execute(
                        "INSERT INTO wallet_adjustments(user_id,admin_id,action,amount_usd,balance_before,balance_after) VALUES(?,?,?,?,?,?)",
                        (target_user_id, uid, wallet_action, amount, before, after)
                    )
                    outcome = "UPDATED"
        context.user_data.pop("wallet_adjustment_action", None)
        if outcome == "NOT_FOUND":
            await reply_to_menu(update, "User ID not found. No balance was changed.", reply_markup=ADMIN_MENU)
        elif outcome == "INSUFFICIENT":
            rate = current_usd_rate()
            await reply_to_menu(update, 
                f"Insufficient balance. Current balance: {balance_pair(before, rate)}. No change made.",
                reply_markup=ADMIN_MENU
            )
        else:
            action_label = "added to" if wallet_action == "ADD" else "deducted from"
            rate = current_usd_rate()
            await reply_to_menu(update, 
                f"✅ Balance updated.\nUser ID: {target_user_id}\nAction: {wallet_action}\n"
                f"Amount: {balance_pair(amount, rate)}\nPrevious: {balance_pair(before, rate)}\n"
                f"New balance: {balance_pair(after, rate)}\nCurrent rate: 1 USD = ৳{rate:g}",
                reply_markup=ADMIN_MENU
            )
            await notify_user(
                context, target_user_id,
                f"Your wallet balance was updated by admin. {money(amount)} was {action_label} your balance.\n"
                f"New balance: {balance_pair(after, rate)}\nCurrent rate: 1 USD = ৳{rate:g}."
            )
        return

    # Admin message editor. Reply keyboards and button callbacks are deliberately not editable.
    if is_admin(uid) and msg in ("✏️ EDIT BOT", "EDIT BOT"):
        context.user_data.clear()
        context.user_data["bot_editor_step"] = "language"
        await reply_to_menu(update, "✏️ BOT MESSAGE EDITOR\nChoose language:", reply_markup=make_reply_keyboard([["English"], ["हिन्दी", "اردو"], ["العربية"], ["🔙 BACK"]], resize_keyboard=True))
        return
    editor_step = context.user_data.get("bot_editor_step")
    if editor_step and is_admin(uid):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.clear()
            await reply_to_menu(update, "Editor closed.", reply_markup=ADMIN_MENU)
            return
        language_map = {"English":"en", "हिन्दी":"hi", "اردو":"ur", "العربية":"ar"}
        if editor_step == "language":
            if msg not in language_map:
                await reply_to_menu(update, "Choose a language from the buttons.", reply_markup=make_reply_keyboard([["English"], ["हिन्दी", "اردو"], ["العربية"], ["🔙 BACK"]], resize_keyboard=True))
                return
            context.user_data["bot_editor_language"] = language_map[msg]
            rows = [[label] for label in BOT_TEXT_LABELS.values()] + [["🔙 BACK"]]
            context.user_data["bot_editor_step"] = "text_key"
            await reply_to_menu(update, "Choose the message to edit:", reply_markup=make_reply_keyboard(rows, resize_keyboard=True))
            return
        if editor_step == "text_key":
            reverse = {v:k for k,v in BOT_TEXT_LABELS.items()}
            if msg not in reverse:
                await reply_to_menu(update, "Choose a message from the buttons.", reply_markup=BACK)
                return
            key = reverse[msg]
            lang = context.user_data["bot_editor_language"]
            with db() as con:
                row = con.execute("SELECT text FROM bot_texts WHERE language=? AND text_key=?", (lang,key)).fetchone()
            current = row["text"] if row else BOT_TEXT_DEFAULTS[key]
            context.user_data["bot_editor_key"] = key
            context.user_data["bot_editor_step"] = "save_text"
            help_text = "Current complete message:\n\n" + current + "\n\nSend the new message. Keep these automatic placeholders unchanged: {display}=automatic name, {profile_code}=unique profile code, {demo_password}=automatic password, {dob}=date of birth, {reward}=reward. Other available placeholders: {new_mail_price}, {profile_id}, {request_id}.\n\nNew Mail Preview must include {display}, {profile_code}, and {demo_password} so the name, code, and Copy button work correctly."
            await reply_to_menu(update, help_text, reply_markup=BACK)
            return
        if editor_step == "save_text":
            new_text = update.message.text
            if not new_text.strip() or len(new_text) > 3500:
                await reply_to_menu(update, "Message must contain 1–3500 characters.", reply_markup=BACK)
                return
            lang = context.user_data["bot_editor_language"]
            key = context.user_data["bot_editor_key"]
            allowed_fields = {"new_mail_price","display","demo_password","profile_code","dob","reward","profile_id","request_id"}
            try:
                fields = {field for _, field, _, _ in string.Formatter().parse(new_text) if field}
            except ValueError:
                await reply_to_menu(update, "Invalid placeholder format. Check the braces, for example: {display}.", reply_markup=BACK)
                return
            unknown = fields - allowed_fields
            if unknown:
                await reply_to_menu(update, "Unknown placeholder: " + ", ".join(sorted(unknown)), reply_markup=BACK)
                return
            if key == "new_mail_preview":
                required = {"display", "profile_code", "demo_password", "dob", "reward"}
                missing = required - fields
                if missing:
                    await reply_to_menu(update, "New Mail Preview must include these placeholders: " + ", ".join("{" + x + "}" for x in sorted(missing)) + "\nThese are required for the automatic name, code, password, and Copy button to work correctly.", reply_markup=BACK)
                    return
            with db() as con:
                con.execute("""INSERT INTO bot_texts(language,text_key,text,updated_by)
                    VALUES(?,?,?,?) ON CONFLICT(language,text_key) DO UPDATE SET
                    text=excluded.text,updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP""",
                    (lang,key,new_text,uid))
            context.user_data.clear()
            await reply_to_menu(update, "✅ Message saved. The new message will appear the next time that step is used. Buttons and their actions have not changed.", reply_markup=ADMIN_MENU)
            return

    # Admin-managed update wizard: publish a version, instructions and optional URL.
    if is_admin(uid) and msg == "📣 PUBLISH UPDATE":
        context.user_data.clear()
        context.user_data["bot_update_step"] = "version"
        await reply_to_menu(update, "🔄 BOT UPDATE\nSend a unique version label (example: 1.2.0):", reply_markup=BACK)
        return
    update_step = context.user_data.get("bot_update_step")
    if update_step and is_admin(uid):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.clear()
            await reply_to_menu(update, "Update setup cancelled.", reply_markup=ADMIN_MENU)
            return
        if update_step == "version":
            version = msg.strip()[:40]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}", version):
                await reply_to_menu(update, "Use a version such as 1.2.0.", reply_markup=BACK)
                return
            context.user_data["bot_update_version"] = version
            context.user_data["bot_update_step"] = "message"
            await reply_to_menu(update, "Send the update details/instructions (max 3000 characters):", reply_markup=BACK)
            return
        if update_step == "message":
            context.user_data["bot_update_message"] = msg[:3000]
            context.user_data["bot_update_step"] = "url"
            await reply_to_menu(update, "Send the official HTTPS update/download URL, or type NONE:", reply_markup=BACK)
            return
        if update_step == "url":
            url = "" if msg.strip().upper() == "NONE" else msg.strip()
            if url and not re.match(r"^https://", url, re.I):
                await reply_to_menu(update, "Please send an HTTPS link, or NONE.", reply_markup=BACK)
                return
            context.user_data["bot_update_url"] = url[:1000]
            context.user_data["bot_update_step"] = "mandatory"
            await reply_to_menu(update, "Make this update mandatory? Reply YES or NO:", reply_markup=make_reply_keyboard([["YES", "NO"], ["🔙 BACK"]], resize_keyboard=True))
            return
        if update_step == "mandatory":
            if msg.upper() not in ("YES", "NO"):
                await reply_to_menu(update, "Reply YES or NO.", reply_markup=make_reply_keyboard([["YES", "NO"], ["🔙 BACK"]], resize_keyboard=True))
                return
            version = context.user_data["bot_update_version"]
            details = context.user_data["bot_update_message"]
            url = context.user_data.get("bot_update_url", "")
            mandatory = 1 if msg.upper() == "YES" else 0
            try:
                with db() as con:
                    con.execute("INSERT INTO bot_updates(version,message,update_url,mandatory,created_by) VALUES(?,?,?,?,?)",
                                (version, details, url, mandatory, uid))
            except sqlite3.IntegrityError:
                context.user_data.clear()
                await reply_to_menu(update, "That version already exists. Start again with a new version.", reply_markup=ADMIN_MENU)
                return
            context.user_data.clear()
            announcement = f"🔔 BOT UPDATE AVAILABLE\nVersion: {version}\n\n{details}"
            if url:
                announcement += f"\n\nUpdate link: {url}"
            announcement += "\n\nOpen 🔄 BOT UPDATE in the menu, review the instructions, then confirm when finished."
            with db() as con:
                recipients = [r["user_id"] for r in con.execute("SELECT user_id FROM users").fetchall()]
            sent = failed = 0
            for target in recipients:
                try:
                    await context.bot.send_message(chat_id=target, text=announcement)
                    sent += 1
                except Exception:
                    failed += 1
            await reply_to_menu(update, 
                f"✅ Update {version} published and broadcast.\nDelivered: {sent}; failed: {failed}.\nMandatory: {'YES' if mandatory else 'NO'}",
                reply_markup=ADMIN_MENU
            )
            return

    # Members can refresh the current menu instantly without an update wizard or acknowledgement.
    if msg == "BOT UPDATE":
        await reply_to_menu(update, "✅ The bot menu has been updated to the latest version.", reply_markup=main_menu(uid))
        return

    # Fictional sample profile flow. Never collect real cookies, tokens, or credentials.
    fb_step = context.user_data.get("facebook_demo_step")
    if fb_step in ("uid", "uid_submit", "sample_ref", "sample_ref_submit"):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            for key in ("facebook_demo_step", "facebook_demo_uid", "facebook_demo_full_code", "facebook_profile_preview"):
                context.user_data.pop(key, None)
            await reply_to_menu(update, "Sample profile request cancelled.", reply_markup=complete_task_menu(uid) if context.user_data.get("complete_task_menu_open") else main_menu(uid))
            return
        if fb_step == "uid":
            candidate = msg.strip()
            if not re.fullmatch(r"[A-Za-z0-9]{1,64}", candidate):
                await reply_to_menu(update, "Send a fictional sample UID using letters or numbers only (1–64 characters).", reply_markup=BACK)
                return
            context.user_data["facebook_demo_uid"] = candidate
            context.user_data["facebook_demo_step"] = "uid_submit"
            await reply_to_menu(update, "UID saved. Press SUBMIT to continue to the sample reference step.", reply_markup=make_reply_keyboard([["SUBMIT"], ["🔙 BACK"]], resize_keyboard=True))
            return
        if fb_step == "uid_submit":
            if msg not in ("SUBMIT", "✅ SUBMIT"):
                await reply_to_menu(update, "Press SUBMIT to continue, or BACK to cancel.", reply_markup=make_reply_keyboard([["SUBMIT"], ["🔙 BACK"]], resize_keyboard=True))
                return
            context.user_data["facebook_demo_step"] = "sample_ref"
            await reply_to_menu(update, "UID submitted. Enter sample text (1–500 words). This is placeholder text only. Do not send actual Facebook cookies, session tokens, passwords, or login data.", reply_markup=BACK)
            return
        if fb_step == "sample_ref":
            sample_ref = msg.strip()
            word_count = len(sample_ref.split())
            if not sample_ref or word_count > 500:
                await reply_to_menu(update, "Enter fictional sample details (1–500 words). Real cookies, session tokens, passwords, and login data are not accepted.", reply_markup=BACK)
                return
            if re.search(r"(?i)(c_user=|xs=|datr=|sb=|sessionid=|access_token=|oauth)", sample_ref):
                await reply_to_menu(update, "This looks like authentication/session data and cannot be submitted. Send fictional sample text only.", reply_markup=BACK)
                return
            context.user_data["facebook_demo_full_code"] = sample_ref
            context.user_data["facebook_demo_step"] = "sample_ref_submit"
            await reply_to_menu(update, "Fictional sample details saved. Press SUBMIT to send the request to Admin (maximum 500 words).", reply_markup=make_reply_keyboard([["SUBMIT"], ["🔙 BACK"]], resize_keyboard=True))
            return
        if msg not in ("SUBMIT", "✅ SUBMIT"):
            await reply_to_menu(update, "Press SUBMIT to send your fictional sample request, or BACK to cancel.", reply_markup=make_reply_keyboard([["SUBMIT"], ["🔙 BACK"]], resize_keyboard=True))
            return
        demo_uid = context.user_data.get("facebook_demo_uid", "")
        sample_ref = context.user_data.get("facebook_demo_full_code", "")
        preview = context.user_data.get("facebook_profile_preview") or {}
        if not demo_uid or not sample_ref or len(sample_ref.split()) > 500 or not preview:
            context.user_data.pop("facebook_demo_step", None)
            await reply_to_menu(update, "Please start again from FACEBOOK COOKIES.", reply_markup=main_menu(uid))
            return
        reward = float(setting("facebook_cookie_price", "0.00") or 0)
        with db() as con:
            cur = con.execute(
                "INSERT INTO facebook_demo_requests(user_id,demo_uid,demo_full_code,reward_usd,status) VALUES(?,?,?,?,'pending')",
                (uid, demo_uid, sample_ref, reward)
            )
            request_id = cur.lastrowid
        for key in ("facebook_demo_step", "facebook_demo_uid", "facebook_demo_full_code", "facebook_profile_preview"):
            context.user_data.pop(key, None)
        await reply_to_menu(update, f"✅ SAMPLE PROFILE SUBMITTED\nRequest ID: #{request_id}\nStatus: PENDING — Admin review.\nFictional sample text only.", reply_markup=main_menu(uid))
        admin_message = (
            f"📘 FACEBOOK SAMPLE PROFILE #{request_id}\nTelegram User ID: {uid}\n"
            f"First Name: {preview['first_name']}\nLast Name: {preview['last_name']}\n"
            f"DOB: {preview['dob']}\n"
            "UID and sample details are hidden in this notification. Use the COPY buttons below to copy the complete values.\n"
            "Status: PENDING\nFICTIONAL SAMPLE ONLY — NO REAL COOKIES OR SESSION DATA."
        )
        with db() as con:
            review_row = con.execute("SELECT id,demo_uid,demo_full_code FROM facebook_demo_requests WHERE id=?", (request_id,)).fetchone()
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(chat_id=admin_id, text=admin_message, reply_markup=facebook_demo_review_buttons(review_row))
            except Exception:
                log.exception("Could not notify admin %s about Facebook sample request %s", admin_id, request_id)
        return

    if msg in ("📘 CREATE FACEBOOK ACCOUNT", "CREATE FACEBOOK ACCOUNT"):
        context.user_data.clear()
        await reply_to_menu(update, 
            bot_text("facebook_entry", user_language(uid)),
            reply_markup=make_reply_keyboard([["🔐 TWO-FACTOR SYSTEM", "🍪 FACEBOOK COOKIES"], ["🔙 BACK"]], resize_keyboard=True)
        )
        return
    if msg in ("🔐 TWO-FACTOR SYSTEM", "TWO-FACTOR SYSTEM"):
        await reply_to_menu(update, bot_text("facebook_two_factor", user_language(uid)), reply_markup=make_reply_keyboard([["🔐 TWO-FACTOR SYSTEM", "🍪 FACEBOOK COOKIES"], ["🔙 BACK"]], resize_keyboard=True))
        return
    if msg in ("🍪 FACEBOOK COOKIES", "FACEBOOK COOKIES"):
        context.user_data.pop("facebook_demo_step", None)
        context.user_data.pop("facebook_demo_uid", None)
        first_name = secrets.choice(["Ayaan", "Arif", "Rayan", "Nabil", "Sami", "Zayan", "Ibrahim", "Adnan"])
        last_name = secrets.choice(["Rahman", "Ahmed", "Hossain", "Hasan", "Khan", "Islam", "Chowdhury", "Mahmud"])
        dob = fake_birth_date()
        sample_password = setting("facebook_sample_password", "").strip()
        if not sample_password:
            await reply_to_menu(update, "Admin has not set the sample profile password yet. Please try again later.", reply_markup=BACK)
            return
        context.user_data["facebook_profile_preview"] = {
            "first_name": first_name, "last_name": last_name, "dob": dob, "password": sample_password
        }
        preview_text = (
            "🍪 FACEBOOK COOKIES — SAMPLE PROFILE\n\n"
            f"First Name: {first_name}\nLast Name: {last_name}\n"
            f"Date of Birth: {dob}\nPassword: {sample_password}\n\n"
            "Fictional sample details only. This does not create or access a Facebook account."
        )
        preview_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("📋 COPY NAME", copy_text=CopyTextButton(text=first_name)),
             InlineKeyboardButton("📋 COPY LAST NAME", copy_text=CopyTextButton(text=last_name))],
            [InlineKeyboardButton("📋 COPY PASSWORD", copy_text=CopyTextButton(text=sample_password))],
            [InlineKeyboardButton("✅ CONFIRM", callback_data="facebook_profile_confirm"),
             InlineKeyboardButton("❌ CANCEL", callback_data="facebook_profile_cancel")]
        ])
        await reply_to_menu(update, preview_text, reply_markup=preview_markup)
        return

    if msg in ("LANGUAGE", "🌐 LANGUAGE", "/language"):
        await language_prompt(update)
        return
    if msg in LANGUAGE_CODES:
        code = LANGUAGE_CODES[msg]
        with db() as con:
            con.execute("UPDATE users SET language=? WHERE user_id=?", (code, uid))
        await reply_to_menu(update, 
            LANGUAGE_TEXT[code]["saved"] + "\n\n" + LANGUAGE_TEXT[code]["welcome"],
            reply_markup=main_menu(update.effective_user.id)
        )
        return

    # Admin gift-card creation wizard: amount -> total users -> validity.
    if msg in ("🗓️ 7 DAYS REPORT PRICE", "7 DAYS REPORT PRICE") and is_admin(uid):
        context.user_data["admin_seven_days_price_waiting"] = True
        current = float(setting("seven_days_report_price", "0.17").strip() or 0.17)
        await reply_to_menu(update, f"Current 7 DAYS REPORT reward: {money(current)}\nSend the new reward amount in USD (example: 0.20). Send 0 to make it free.", reply_markup=BACK)
        return
    if context.user_data.get("admin_seven_days_price_waiting") and is_admin(uid):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.pop("admin_seven_days_price_waiting", None)
            await reply_to_menu(update, "7 DAYS REPORT price update cancelled.", reply_markup=ADMIN_MENU)
            return
        try:
            amount = round(float(msg.replace(",", "")), 2)
            if amount < 0 or amount > 10000: raise ValueError()
        except ValueError:
            await reply_to_menu(update, "Enter a valid USD amount from 0 to 10000.", reply_markup=BACK)
            return
        set_setting("seven_days_report_price", amount)
        context.user_data.pop("admin_seven_days_price_waiting", None)
        await reply_to_menu(update, f"✅ 7 DAYS REPORT reward updated to {money(amount)}.", reply_markup=ADMIN_MENU)
        return

    if msg in ("💵 NEW MAIL PRICE", "NEW MAIL PRICE", "SET NEW MAIL PRICE") and is_admin(uid):
        context.user_data["admin_new_mail_price_waiting"] = True
        current = float(setting("new_mail_price", "0.17").strip() or 0.17)
        await reply_to_menu(update, f"Current NEW MAIL reward: {money(current)}\nSend the new reward amount in USD (example: 0.20). Send 0 to make it free.", reply_markup=BACK)
        return
    if context.user_data.get("admin_new_mail_price_waiting") and is_admin(uid):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.pop("admin_new_mail_price_waiting", None)
            await reply_to_menu(update, "NEW MAIL price update cancelled.", reply_markup=ADMIN_MENU)
            return
        try:
            amount = round(float(msg.replace(",", "")), 2)
            if amount < 0 or amount > 10000:
                raise ValueError()
        except ValueError:
            await reply_to_menu(update, "Enter a valid USD amount from 0 to 10000.", reply_markup=BACK)
            return
        set_setting("new_mail_price", amount)
        context.user_data.pop("admin_new_mail_price_waiting", None)
        await reply_to_menu(update, f"✅ NEW MAIL reward updated to {money(amount)}. New submissions will use this amount; existing pending submissions keep their saved reward.", reply_markup=ADMIN_MENU)
        return

    if msg in ("🎁 CREATE GIFT", "CREATE GIFT") and is_admin(uid):
        context.user_data.clear()
        context.user_data["gift_create_step"] = "amount"
        await reply_to_menu(update, "Enter gift amount in USD (example: 5):", reply_markup=BACK)
        return
    gift_step = context.user_data.get("gift_create_step")
    if gift_step and is_admin(uid):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.clear()
            await reply_to_menu(update, "Gift creation cancelled.", reply_markup=ADMIN_MENU)
            return
        if gift_step == "amount":
            try:
                amount = round(float(msg.replace(",", "")), 2)
                if amount <= 0 or amount > 100000:
                    raise ValueError()
            except ValueError:
                await reply_to_menu(update, "Enter a valid amount greater than $0 (maximum $100,000).", reply_markup=BACK)
                return
            context.user_data["gift_amount"] = amount
            context.user_data["gift_create_step"] = "max_uses"
            await reply_to_menu(update, "How many different users can redeem this code? Enter a whole number (1-100000):", reply_markup=BACK)
            return
        if gift_step == "max_uses":
            try:
                max_uses = int(msg)
                if max_uses < 1 or max_uses > 100000:
                    raise ValueError()
            except ValueError:
                await reply_to_menu(update, "Enter a whole number from 1 to 100000.", reply_markup=BACK)
                return
            context.user_data["gift_max_uses"] = max_uses
            context.user_data["gift_create_step"] = "validity"
            await reply_to_menu(update, "Enter validity, e.g. 1S (1 second), 1M (1 minute), 2H (2 hours), 1D (1 day), 1Y (1 year):", reply_markup=BACK)
            return
        if gift_step == "validity":
            match = re.fullmatch(r"([1-9][0-9]*)\s*([SMHDY])", msg.strip().upper())
            if not match:
                await reply_to_menu(update, "Invalid duration. Use a number plus S, M, H, D, or Y (example: 30M, 2H, 1D, 1Y).", reply_markup=BACK)
                return
            value, unit = int(match.group(1)), match.group(2)
            seconds_per_unit = {"S":1, "M":60, "H":3600, "D":86400, "Y":365*86400}
            duration_seconds = value * seconds_per_unit[unit]
            if duration_seconds > 10 * 365 * 86400:
                await reply_to_menu(update, "Maximum validity is 10 years.", reply_markup=BACK)
                return
            expires_at = int((datetime.now(timezone.utc) + timedelta(seconds=duration_seconds)).timestamp())
            amount = context.user_data["gift_amount"]
            max_uses = context.user_data["gift_max_uses"]
            code = "SMGC-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(12))
            with db() as con:
                con.execute("INSERT INTO gift_cards(code,amount_usd,max_uses,uses_count,expires_at) VALUES(?,?,?,0,?)",
                            (code, amount, max_uses, expires_at))
            context.user_data.clear()
            gift_message = (
                f"✅ GIFT CODE CREATED SUCCESSFULLY\n\n"
                f"🎁 Code: {code}\n"
                f"💵 Amount: {money(amount)}\n"
                f"👥 User limit: {max_uses}\n"
                f"⏳ Validity: {match.group(0).upper()}\n\n"
                "Tap the button below to copy the gift code and share it with a user."
            )
            gift_copy_markup = InlineKeyboardMarkup([[
                InlineKeyboardButton("📋 COPY GIFT CODE", copy_text=CopyTextButton(text=code))
            ]])
            await update.message.reply_text(gift_message, reply_markup=gift_copy_markup)
            await update.message.reply_text("Admin menu:", reply_markup=ADMIN_MENU)
            return

    # Restore an unfinished admin task draft after a restart or a new chat session.
    if is_admin(uid) and not context.user_data.get("task_builder_step"):
        with db() as con:
            draft = con.execute("SELECT * FROM task_drafts WHERE admin_id=?", (uid,)).fetchone()
        if draft:
            context.user_data.update({
                "task_builder_step": draft["step"], "task_details": draft["details"],
                "task_reference_file_id": draft["reference_file_id"],
                "task_reference_type": draft["reference_type"],
                "task_max_members": draft["max_members"], "task_reward": draft["reward_usd"]
            })
    # Admin task-builder wizard (for ordinary, lawful tasks; not account farming).
    builder = context.user_data.get("task_builder_step")
    if builder and is_admin(uid) and msg in ("🔙 BACK", "BACK"):
        with db() as con:
            con.execute("DELETE FROM task_drafts WHERE admin_id=?", (uid,))
        context.user_data.clear()
        await reply_to_menu(update, "Task draft cancelled.", reply_markup=ADMIN_MENU)
        return
    if builder and is_admin(uid):
        if builder == "description":
            context.user_data["task_details"] = msg[:2000]
            context.user_data["task_builder_step"] = "media_choice"
            save_task_draft(uid, context.user_data)
            await reply_to_menu(update, "Attach a reference screenshot/video? Reply YES or NO.", reply_markup=BACK)
            return
        if builder == "media_choice":
            if msg.upper() in ("YES", "Y"):
                context.user_data["task_builder_step"] = "reference_media"
                save_task_draft(uid, context.user_data)
                await reply_to_menu(update, "Send the reference photo/video now, or type SKIP.", reply_markup=BACK)
            elif msg.upper() in ("NO", "N", "SKIP"):
                context.user_data["task_reference_file_id"] = ""
                context.user_data["task_reference_type"] = ""
                context.user_data["task_builder_step"] = "max_members"
                save_task_draft(uid, context.user_data)
                await reply_to_menu(update, "Enter the maximum number of members who can take this task:", reply_markup=BACK)
            else:
                await reply_to_menu(update, "Please reply YES or NO.", reply_markup=BACK)
            return
        if builder == "reference_media" and msg.upper() == "SKIP":
            context.user_data["task_reference_file_id"] = ""
            context.user_data["task_reference_type"] = ""
            context.user_data["task_builder_step"] = "max_members"
            save_task_draft(uid, context.user_data)
            await reply_to_menu(update, "Enter the maximum number of members who can take this task:", reply_markup=BACK)
            return
        if builder == "max_members":
            try:
                maximum = int(msg)
                if maximum < 1 or maximum > 100000: raise ValueError()
            except ValueError:
                await reply_to_menu(update, "Enter a whole number from 1 to 100000.", reply_markup=BACK)
                return
            context.user_data["task_max_members"] = maximum
            context.user_data["task_builder_step"] = "reward"
            save_task_draft(uid, context.user_data)
            await reply_to_menu(update, "Enter reward per approved task in USD (example: 0.25):", reply_markup=BACK)
            return
        if builder == "reward":
            try:
                reward = round(float(msg), 2)
                if reward <= 0: raise ValueError()
            except ValueError:
                await reply_to_menu(update, "Enter a valid reward greater than 0.", reply_markup=BACK)
                return
            context.user_data["task_reward"] = reward
            context.user_data["task_builder_step"] = "publish"
            save_task_draft(uid, context.user_data)
            preview = f"Task preview\n\nInstructions:\n{context.user_data['task_details']}\n\nMaximum members: {context.user_data['task_max_members']}\nReward: {money(reward)}"
            await reply_to_menu(update, preview + "\n\nPress PUBLISH TASK to publish, or BACK to cancel.", reply_markup=make_reply_keyboard([["✅ DONE — PUBLISH TASK"], ["🔙 BACK"]], resize_keyboard=True))
            return
        if builder == "publish":
            if msg != "✅ DONE — PUBLISH TASK":
                await reply_to_menu(update, "Press ✅ DONE — PUBLISH TASK to publish, or BACK to cancel.", reply_markup=BACK)
                return
            with db() as con:
                cur = con.execute("""INSERT INTO published_tasks(created_by,details,reference_file_id,reference_type,max_members,reward_usd)
                    VALUES(?,?,?,?,?,?)""", (uid, context.user_data["task_details"], context.user_data.get("task_reference_file_id", ""), context.user_data.get("task_reference_type", ""), context.user_data["task_max_members"], context.user_data["task_reward"]))
                task_id = cur.lastrowid
                members = [r["user_id"] for r in con.execute("SELECT user_id FROM users").fetchall()]
            details = context.user_data["task_details"]
            reward = context.user_data["task_reward"]
            with db() as con:
                con.execute("DELETE FROM task_drafts WHERE admin_id=?", (uid,))
            context.user_data.clear()
            await reply_to_menu(update, f"Task #{task_id} published. Members notified: {len(members)}.", reply_markup=ADMIN_MENU)
            for member_id in members:
                try:
                    await context.bot.send_message(member_id, task_ui(member_id, "new", id=task_id, reward=money(reward)))
                except Exception:
                    pass
            return

    if context.user_data.get("awaiting_task_submit") and msg == "📨 SEND TO ADMIN":
        task_id = int(context.user_data["awaiting_task_submit"])
        proof_id = context.user_data.get("task_proof_file_id", "")
        proof_type = context.user_data.get("task_proof_type", "")
        if not proof_id:
            await reply_to_menu(update, task_ui(uid, "proof_first"), reply_markup=BACK)
            return
        with db() as con:
            con.execute("""INSERT INTO task_submissions(task_id,user_id,proof_file_id,proof_type)
                VALUES(?,?,?,?)""", (task_id, uid, proof_id, proof_type))
            sid = con.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            con.execute("UPDATE task_claims SET status='pending' WHERE task_id=? AND user_id=?", (task_id, uid))
        context.user_data.clear()
        await reply_to_menu(update, task_ui(uid, "proof_sent", id=sid), reply_markup=main_menu(update.effective_user.id))
        await notify_admin_review(context, f"Task proof pending #{sid}\nTask: #{task_id}\nMember: {uid}\nUse /view_proof {sid} to inspect the proof.", "submission", sid)
        return

    if msg in ("🔙 BACK", "BACK"):
        if is_admin(uid):
            with db() as con:
                con.execute("DELETE FROM task_drafts WHERE admin_id=?", (uid,))
        return_to_tasks = context.user_data.get("claim_task_child_open")
        context.user_data.clear()
        if return_to_tasks:
            context.user_data["complete_task_menu_open"] = True
            await reply_to_menu(update, "Claim Task — choose an option:", reply_markup=complete_task_menu(uid))
        else:
            await reply_to_menu(update, "Main menu", reply_markup=main_menu(update.effective_user.id))
        return
    if msg in ("👨‍👩‍👧‍👦 REFERRAL", "👥 REFERRAL", "REFERRAL"):
        bot_username = context.bot.username or ""
        link = f"https://t.me/{bot_username}?start=ref_{uid}" if bot_username else f"Use /start ref_{uid}"
        with db() as con:
            count = con.execute("SELECT COUNT(*) n FROM referrals WHERE referrer_id=?", (uid,)).fetchone()["n"]
            totals = con.execute("SELECT kind,COALESCE(SUM(amount_usd),0) amount FROM referral_ledger WHERE referrer_id=? GROUP BY kind", (uid,)).fetchall()
        earned = {r["kind"]: float(r["amount"]) for r in totals}
        rate = float(setting("usd_rate", "120"))
        bonus_bdt = earned.get("bonus", 0) * rate
        commission = earned.get("commission", 0)
        await reply_to_menu(update, f"Your referral link:\n{link}\n\nInvited members: {count}\nReferral bonus: ৳{bonus_bdt:.2f}\nTask commission: {money(commission)}", reply_markup=main_menu(update.effective_user.id))
        return
    if msg in ("🆘 SUPPORT", "SUPPORT"):
        support_text = (
            "📞 CUSTOMER SUPPORT CENTER\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "Dear Member,\n"
            "For any issues or questions, please contact us using the buttons below. "
            "We will try to resolve them as quickly as possible.\n\n"
            "⚠️ Note: Please avoid sending unnecessary messages.\n"
            "Thank you!"
        )
        support_buttons = InlineKeyboardMarkup([
            [InlineKeyboardButton("👨‍💻 Admin Support", url="https://t.me/akifahmmed12_2_0")],
            [InlineKeyboardButton("📢 Official Channel", url="https://t.me/SM_GMAIL_FARMER_OFFICIAL")],
        ])
        await reply_to_menu(
            update, support_text,
            reply_markup=support_buttons
        )
        return
    if msg in ("📋 TASKS", "TASKS"):
        with db() as con:
            rows = con.execute("""SELECT t.id,t.details,t.reward_usd,t.max_members,
                (SELECT COUNT(*) FROM task_claims c WHERE c.task_id=t.id AND c.status='approved') AS taken
                FROM published_tasks t WHERE t.status='active' ORDER BY t.id DESC LIMIT 30""").fetchall()
        if not rows:
            await reply_to_menu(update, task_ui(uid, "none"), reply_markup=main_menu(update.effective_user.id))
            return
        buttons = [[f"TASK #{r['id']}"] for r in rows if r["taken"] < r["max_members"]]
        buttons.append(["🔙 BACK"])
        summary = "\n".join([task_ui(uid, "slots", id=r["id"], reward=money(r["reward_usd"]), slots=max(0,r["max_members"]-r["taken"])) for r in rows])
        await reply_to_menu(update, summary, reply_markup=make_reply_keyboard(buttons, resize_keyboard=True))
        return
    if msg.startswith("TASK #") and msg[6:].isdigit():
        task_id = int(msg[6:])
        with db() as con:
            row = con.execute("""SELECT t.*,(SELECT COUNT(*) FROM task_claims c WHERE c.task_id=t.id AND c.status='approved') AS taken
                FROM published_tasks t WHERE t.id=? AND t.status='active'""", (task_id,)).fetchone()
        if not row:
            await reply_to_menu(update, task_ui(uid, "not_found"), reply_markup=main_menu(update.effective_user.id))
            return
        if row["taken"] >= row["max_members"]:
            await reply_to_menu(update, task_ui(uid, "full"), reply_markup=main_menu(update.effective_user.id))
            return
        context.user_data["selected_task_id"] = task_id
        translated_details = await translate_task_details(task_id, row["details"], user_language(uid))
        ui = TASK_UI_TEXT.get(user_language(uid), TASK_UI_TEXT["en"])
        await reply_to_menu(update, f"Task #{task_id}\n\n{translated_details}\n\n{ui['reward']}: {money(row['reward_usd'])}\n{ui['remaining']}: {row['max_members']-row['taken']}", reply_markup=make_reply_keyboard([[f"☑️ CHECK #{task_id}"], ["🔙 BACK"]], resize_keyboard=True))
        if row["reference_file_id"]:
            if row["reference_type"] == "photo":
                await update.message.reply_photo(row["reference_file_id"], caption=f"Task #{task_id} reference")
            else:
                await update.message.reply_video(row["reference_file_id"], caption=f"Task #{task_id} reference")
        return
    if msg.startswith("☑️ CHECK #") and msg[10:].isdigit():
        task_id = int(msg[10:])
        with db() as con:
            row = con.execute("""SELECT t.max_members,t.details,t.reference_file_id,t.reference_type,
                (SELECT COUNT(*) FROM task_claims c WHERE c.task_id=t.id AND c.status='approved') AS taken
                FROM published_tasks t WHERE t.id=? AND t.status='active'""", (task_id,)).fetchone()
            if not row or row["taken"] >= row["max_members"]:
                await reply_to_menu(update, task_ui(uid, "unavailable"), reply_markup=main_menu(update.effective_user.id))
                return
            old = con.execute("SELECT status FROM task_claims WHERE task_id=? AND user_id=?", (task_id, uid)).fetchone()
            approved_before = con.execute(
                "SELECT 1 FROM task_submissions WHERE task_id=? AND user_id=? AND status='approved' LIMIT 1",
                (task_id, uid)
            ).fetchone()
            if approved_before or (old and old["status"] in ("claimed", "pending", "approved")):
                await reply_to_menu(update, task_ui(uid, "already"), reply_markup=main_menu(update.effective_user.id))
                return
            if old:
                con.execute("UPDATE task_claims SET status='claimed',claimed_at=CURRENT_TIMESTAMP WHERE task_id=? AND user_id=?", (task_id, uid))
            else:
                con.execute("INSERT INTO task_claims(task_id,user_id,status) VALUES(?,?,'claimed')", (task_id, uid))
        context.user_data["awaiting_task_proof"] = task_id
        await reply_to_menu(update, task_ui(uid, "claimed"), reply_markup=BACK)
        if row["reference_file_id"]:
            if row["reference_type"] == "photo":
                await update.message.reply_photo(row["reference_file_id"], caption=f"Task #{task_id} reference")
            else:
                await update.message.reply_video(row["reference_file_id"], caption=f"Task #{task_id} reference")
        return

    if msg in ("✉️ CREATE MAIL", "CREATE MAIL"):
        # Keep the member Create Mail submenu separate from admin review queues.
        context.user_data["profile_menu_active"] = True
        context.user_data.pop("approval_menu_active", None)
        context.user_data.pop("approval_waiting_order_id", None)
        context.user_data.pop("approval_kind", None)
        context.user_data.pop("profile_preview", None)
        await reply_to_menu(update, bot_text("create_mail_prompt", user_language(uid)), reply_markup=profile_menu(uid))
        return
    if msg in ("📚 MY ALL ACCOUNT", "MY ALL ACCOUNT", "📂 MY ALL ACCOUNT"):
        with db() as con:
            rows = con.execute(
                "SELECT display_name AS item_name,status,reward_usd,created_at,'PROFILE' AS item_type FROM profiles WHERE user_id=? "
                "UNION ALL "
                "SELECT 'Facebook UID: ' || demo_uid AS item_name,status,reward_usd,created_at,'FACEBOOK SAMPLE' AS item_type FROM facebook_demo_requests WHERE user_id=? "
                "ORDER BY created_at DESC LIMIT 100",
                (uid, uid)
            ).fetchall()
        if not rows:
            await reply_to_menu(update,
                bot_text("my_accounts_empty", user_language(uid)),
                reply_markup=PROFILE_MENU
            )
            return
        status_labels = {
            "pending": "⏳ Pending / Admin Approval",
            "processing": "🔄 Processing",
            "approved": "✅ Approved",
            "confirmed": "✅ Confirmed",
            "rejected": "❌ Rejected",
        }
        lines = ["📚 MY ALL ACCOUNT", ""]
        for index, row in enumerate(rows, 1):
            status = status_labels.get(row["status"], row["status"].replace("_", " ").title())
            paid = float(row["reward_usd"] or 0) if row["status"] == "approved" else 0.0
            lines.append(f"{index}. [{row['item_type']}] {row['item_name']}\n   {status}  |  Amount: {money(paid)}")
        lines.append("\nShowing your latest 100 profile and Facebook sample records. Sample data only.")
        await reply_to_menu(update, "\n".join(lines), reply_markup=PROFILE_MENU)
        return
    # Admin selections are handled by the dedicated Pending Gmail queues below.
    # Keep this member-side account/profile creation flow inaccessible to admins.
    if (not is_admin(uid) or context.user_data.get("profile_menu_active")) and msg in ("📂 OLD MAIL", "OLD MAIL"):
        reward = float(setting("old_mail_price", "0.30").strip() or "0.30")
        context.user_data["old_mail_intro"] = True
        context.user_data["old_mail_data"] = {}
        await reply_to_menu(update,
            f"📂 OLD MAIL\nMinimum age: 61 days\nReward per simple profile: {money(reward)}",
            reply_markup=make_reply_keyboard([["📩 SUBMIT OLD MAIL"], ["🔙 CANCEL"]])
        )
        return
    if (not is_admin(uid) or context.user_data.get("profile_menu_active")) and msg in ("📩 SUBMIT OLD MAIL", "SUBMIT OLD MAIL"):
        context.user_data.pop("old_mail_intro", None)
        context.user_data["old_mail_step"] = "email"
        context.user_data["old_mail_data"] = {}
        await reply_to_menu(update, "Please send a fictional simple mail name (without @gmail.com).", reply_markup=make_reply_keyboard([["🔙 BACK", "❌ CANCEL"]]))
        return
    if (not is_admin(uid) or context.user_data.get("profile_menu_active")) and msg in ("🆕 NEW MAIL", "NEW MAIL", "🗓️ 7 DAYS REPORT", "7 DAYS REPORT"):
        is_seven_day_report = msg in ("🗓️ 7 DAYS REPORT", "7 DAYS REPORT")
        is_old_mail = msg in ("📂 OLD MAIL", "OLD MAIL")
        profile_type = "7 DAYS REPORT" if is_seven_day_report else ("OLD MAIL" if is_old_mail else "NEW MAIL")
        lang = user_language(uid)
        template = bot_text("new_mail_preview", lang, display="{display}", profile_code="{profile_code}", demo_password="{demo_password}", dob="{dob}", reward="{reward}")
        display = profile_name() if "{display}" in template else ""
        demo_password = demo_profile_password() if "{demo_password}" in template else ""
        dob = fake_birth_date() if "{dob}" in template else ""
        code = "SMV-" + secrets.token_hex(4).upper()
        reward_key = "seven_days_report_price" if is_seven_day_report else ("old_mail_price" if is_old_mail else "new_mail_price")
        reward_default = "0.30" if is_old_mail else "0.17"
        reward = float(setting(reward_key, reward_default).strip() or float(reward_default))
        context.user_data["profile_preview"] = {
            "profile_type": profile_type, "display_name": display,
            "demo_password": demo_password, "birth_date": dob, "profile_code": code,
            "reward_usd": reward
        }
        preview = bot_text("new_mail_preview", lang, display=display, profile_code=code, demo_password=demo_password, dob=dob, reward=money(reward))
        buttons = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📋 Copy Name", copy_text=CopyTextButton(text=display)),
                InlineKeyboardButton("📋 Copy Password", copy_text=CopyTextButton(text=demo_password))
            ],
            [
                InlineKeyboardButton("Confirm", callback_data="demo_profile_confirm"),
                InlineKeyboardButton("Cancel", callback_data="demo_profile_cancel")
            ]
        ])
        if is_old_mail:
            preview = "📂 OLD MAIL — SIMPLE ORDER\n\n" + preview + "\n\nFictional simple profile only. No real Gmail account is created or accessed."
        elif is_seven_day_report:
            preview = "🗓️ 7 DAYS REPORT\n\n" + preview + "\n\nValidity: 7 days from approval.\n⚠️ WARNING: Your reward will be added to your wallet within 7 days. In some cases, processing may take up to 8 days."
        await reply_to_menu(update, preview, reply_markup=buttons)
        return
    if msg in ("🧩 ADD TASKS", "ADD TASKS"):
        await reply_to_menu(update, "Only Admin can create and publish tasks. Open 📋 TASKS to view available tasks.", reply_markup=main_menu(update.effective_user.id))
        return
    if msg in ("🥷 PROFILE", "👤 PROFILE", "PROFILE", "👤 USER PANEL", "USER PANEL"):
        user = update.effective_user
        with db() as con:
            p = con.execute("SELECT COUNT(*) n FROM profiles WHERE user_id=?", (uid,)).fetchone()["n"]
            t = con.execute("SELECT COUNT(*) n FROM tasks WHERE user_id=?", (uid,)).fetchone()["n"]
        username = f"@{user.username}" if user.username else "Not set"
        full_name = user.full_name or user.first_name or "Not set"
        with db() as con:
            balance_row = con.execute("SELECT balance_usd FROM users WHERE user_id=?", (uid,)).fetchone()
        balance = float(balance_row["balance_usd"] or 0) if balance_row else 0.0
        country, currency_code, local_balance = await local_currency_balance(uid, balance)
        caption = (
            "👤 MY PROFILE\n"
            "━━━━━━━━━━━━━━━━\n\n"
            f"Name\n{full_name}\n\n"
            f"Username\n{username}\n\n"
            f"Telegram ID\n{uid}\n\n"
            "💰 WALLET BALANCE\n"
            f"USDT: {money(balance)} | {local_balance}\n"
            f"Currency: {country} ({currency_code})\n\n"
            f"Profile requests: {p}  |  Task records: {t}"
        )
        photos = await context.bot.get_user_profile_photos(user_id=uid, limit=1)
        if photos.total_count and photos.photos:
            await update.message.reply_photo(photo=photos.photos[0][0].file_id, caption=caption, reply_markup=main_menu(uid))
        else:
            await reply_to_menu(update, caption + "\n\nProfile photo: Not set", reply_markup=main_menu(uid))
        return
    if msg in ("💰 WALLET", "WALLET", "💰 BALANCE", "BALANCE"):
        context.user_data.pop("wallet_adjustment_action", None)
        await show_wallet(update, uid, context)
        return
    if context.user_data.get("wallet_menu_active") and msg in ("🔙 BACK", "BACK"):
        context.user_data.pop("wallet_menu_active", None)
        context.user_data.pop("awaiting_wallet_country", None)
        context.user_data.pop("wallet_currency_options", None)
        await reply_to_menu(update, "Returned to main menu.", reply_markup=main_menu(uid))
        return
    if msg in ("🌍 CHANGE CURRENCY", "CHANGE CURRENCY"):
        context.user_data["awaiting_wallet_country"] = True
        await reply_to_menu(update, "🔎 CURRENCY SETTINGS\n\nSend your country name (for example: Bangladesh, Pakistan, or India).", reply_markup=BACK)
        return
    if context.user_data.get("awaiting_wallet_country") and msg in ("🔙 BACK", "BACK", "CANCEL"):
        context.user_data.pop("awaiting_wallet_country", None)
        context.user_data.pop("wallet_currency_options", None)
        await show_wallet(update, uid, context)
        return
    if context.user_data.get("awaiting_wallet_country"):
        context.user_data["awaiting_wallet_country"] = False
        matches = await search_wallet_countries(msg)
        if not matches:
            context.user_data["awaiting_wallet_country"] = True
            await reply_to_menu(update, "No country found. Please try another country name:", reply_markup=BACK)
            return
        context.user_data["wallet_currency_options"] = {f"{x['country_code']}:{x['currency_code']}":x for x in matches}
        buttons = [[InlineKeyboardButton(f"{x['country']} — {x['currency_name']} ({x['currency_code']})", callback_data=f"wallet_currency:pick:{x['country_code']}:{x['currency_code']}")] for x in matches]
        buttons.append([InlineKeyboardButton("🔙 BACK", callback_data="wallet_currency:back")])
        await reply_to_menu(update, "Select your country to set its currency:", reply_markup=InlineKeyboardMarkup(buttons))
        return
    if msg in ("🎁 GIFT CARD", "GIFT CARD"):
        context.user_data["awaiting_gift"] = True
        await reply_to_menu(update, "Send your gift card code:", reply_markup=BACK)
        return
    if context.user_data.pop("awaiting_gift", False):
        code = msg.strip().upper()
        error = None
        credited_amount = None
        with db() as con:
            card = con.execute("SELECT amount_usd,status,max_uses,uses_count,expires_at FROM gift_cards WHERE code=?", (code,)).fetchone()
            if not card:
                error = "Invalid gift code."
            elif card["status"] != "active":
                error = "This gift code is no longer active."
            elif card["expires_at"] and int(time.time()) >= card["expires_at"]:
                con.execute("UPDATE gift_cards SET status='expired' WHERE code=? AND status='active'", (code,))
                error = "This gift code has expired."
            elif con.execute("SELECT 1 FROM gift_card_redemptions WHERE code=? AND user_id=?", (code, uid)).fetchone():
                error = "You have already used this gift code."
            elif card["uses_count"] >= card["max_uses"]:
                con.execute("UPDATE gift_cards SET status='redeemed' WHERE code=? AND status='active'", (code,))
                error = "This gift code has reached its user limit."
            else:
                changed = con.execute(
                    "UPDATE gift_cards SET uses_count=uses_count+1, status=CASE WHEN uses_count+1>=max_uses THEN 'redeemed' ELSE 'active' END, redeemed_by=COALESCE(redeemed_by,?), redeemed_at=CURRENT_TIMESTAMP WHERE code=? AND status='active' AND uses_count<max_uses AND (expires_at=0 OR expires_at>?)",
                    (uid, code, int(time.time()))
                )
                if changed.rowcount != 1:
                    error = "This gift code is expired or has reached its user limit."
                else:
                    try:
                        con.execute("INSERT INTO gift_card_redemptions(code,user_id) VALUES(?,?)", (code, uid))
                    except sqlite3.IntegrityError:
                        con.execute("UPDATE gift_cards SET uses_count=uses_count-1, status='active' WHERE code=?", (code,))
                        error = "You have already used this gift code."
                    if not error:
                        credited_amount = float(card["amount_usd"])
                        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (credited_amount, uid))
        if error:
            await reply_to_menu(update, error, reply_markup=main_menu(update.effective_user.id))
        else:
            await reply_to_menu(update, f"Gift code redeemed. Added {money(credited_amount)} to your balance.", reply_markup=main_menu(update.effective_user.id))
        return
    if msg in ("💸 WITHDRAW", "WITHDRAW", "💸 WITHDRAW NOW", "WITHDRAW NOW"):
        context.user_data.clear()
        context.user_data["withdraw_step"] = "method"
        await reply_to_menu(update, "Choose withdrawal method:", reply_markup=make_reply_keyboard([["₮ USDT WITHDRAW", "🇧🇩 BANGLADESH WITHDRAW"], ["🔙 BACK"]], resize_keyboard=True))
        return
    step = context.user_data.get("withdraw_step")
    if step == "method":
        if msg in ("₮ USDT WITHDRAW", "USDT", "USDT WITHDRAW"):
            context.user_data["withdraw_method"] = "USDT"
            context.user_data["withdraw_step"] = "network"
            await reply_to_menu(update, "Choose USDT network:", reply_markup=make_reply_keyboard([["Polygon Network"], ["BEP20 (BSC)"], ["🔙 BACK"]], resize_keyboard=True))
            return
        if msg in ("🇧🇩 BANGLADESH WITHDRAW", "BANGLADESH"):
            context.user_data["withdraw_method"] = "BANGLADESH"
            context.user_data["withdraw_step"] = "bd_method"
            await reply_to_menu(update, "Choose payment method:", reply_markup=make_reply_keyboard([["bKash", "Nagad"], ["Rocket", "Upay"], ["🔙 BACK"]], resize_keyboard=True))
            return
        await reply_to_menu(update, "Please choose USDT or Bangladesh withdrawal.", reply_markup=BACK)
        return
    if step == "network":
        if msg not in ("Polygon Network", "BEP20 (BSC)"):
            await reply_to_menu(update, "Please select Polygon Network or BEP20 (BSC).", reply_markup=BACK)
            return
        context.user_data["withdraw_network"] = msg
        context.user_data["withdraw_step"] = "address"
        network_label = "BEP20 (BSC)" if msg == "BEP20 (BSC)" else "Polygon"
        await reply_to_menu(update, f"Send your address ({network_label} USDT wallet address):", reply_markup=BACK)
        return

    if step == "address":
        address = msg.strip()
        if len(address) != 42 or not address.startswith("0x") or any(c not in "0123456789abcdefABCDEF" for c in address[2:]):
            network_label = "BEP20 (BSC)" if context.user_data.get("withdraw_network") == "BEP20 (BSC)" else "Polygon"
            await reply_to_menu(update, f"Invalid {network_label} wallet address. Please send a valid 0x wallet address.", reply_markup=BACK)
            return
        context.user_data["withdraw_destination"] = address
        context.user_data["withdraw_step"] = "amount"
        if context.user_data.get("withdraw_network") == "BEP20 (BSC)":
            usdt_min = float(setting("bep20_minimum", "10"))
            usdt_fee = float(setting("bep20_fee", "0.30"))
        else:
            usdt_min = float(setting("usdt_minimum", "1.10"))
            usdt_fee = float(setting("usdt_fee", "0.10"))
        await reply_to_menu(update, f"Minimum withdrawal: {usdt_min:.2f} USDT\nFee: {usdt_fee:.2f} USDT\nNet payout at minimum: {max(0, usdt_min-usdt_fee):.2f} USDT.\nEnter withdrawal amount:", reply_markup=BACK)
        return

    if step == "bd_method":
        if msg not in ("bKash", "Nagad", "Rocket", "Upay"):
            await reply_to_menu(update, "Choose bKash, Nagad, Rocket, or Upay.", reply_markup=BACK)
            return
        context.user_data["withdraw_bd_method"] = msg
        context.user_data["withdraw_step"] = "bd_phone"
        await reply_to_menu(update, "Send your " + msg + " account phone number:", reply_markup=BACK)
        return
    if step == "bd_phone":
        phone = "".join(ch for ch in msg if ch.isdigit())
        if len(phone) not in (10, 11, 12, 13):
            await reply_to_menu(update, "Please send a valid mobile wallet number.", reply_markup=BACK)
            return
        context.user_data["withdraw_destination"] = phone
        context.user_data["withdraw_step"] = "amount"
        bdt_min = float(setting("bdt_minimum", "55"))
        await reply_to_menu(update, 
            f"Minimum withdrawal: ৳{bdt_min:g}. Bangladesh withdrawal charges:\n"
            "৳55–৳100: ৳5 flat fee\n"
            "৳101–৳500: 7% fee\n"
            "৳501–৳999: 6% fee\n"
            "৳1,000 and above: 5% fee\n"
            "Enter amount in BDT:",
            reply_markup=BACK
        )
        return
    if step == "amount":
        method = context.user_data.get("withdraw_bd_method") or context.user_data.get("withdraw_method")
        dest = context.user_data.get("withdraw_destination", "")
        network = context.user_data.get("withdraw_network", "")
        try:
            amount = round(float(msg.replace(",", "")), 2)
            if amount <= 0:
                raise ValueError()
        except ValueError:
            await reply_to_menu(update, "Enter a valid positive amount.", reply_markup=BACK)
            return
        rate = float(setting("usd_rate", "120"))
        if method == "USDT":
            if network == "BEP20 (BSC)":
                usdt_min = float(setting("bep20_minimum", "10"))
                fee = float(setting("bep20_fee", "0.30"))
            else:
                usdt_min = float(setting("usdt_minimum", "1.10"))
                fee = float(setting("usdt_fee", "0.10"))
            if amount < usdt_min:
                await reply_to_menu(update, f"Minimum withdrawal is {usdt_min:.2f} USDT (fee {fee:.2f} USDT).", reply_markup=BACK)
                return
            if fee >= amount:
                await reply_to_menu(update, "Configured USDT fee must be lower than the withdrawal amount. Contact Admin.", reply_markup=main_menu(update.effective_user.id))
                context.user_data.clear()
                return
            currency, fee, net = "USDT", fee, round(amount - fee, 2)
            debit_usd = amount
        else:
            bdt_min = float(setting("bdt_minimum", "55"))
            flat_limit = float(setting("bdt_flat_limit", "100"))
            flat_fee = float(setting("bdt_flat_fee", "5"))
            if amount < bdt_min:
                await reply_to_menu(update, f"Minimum Bangladesh withdrawal is ৳{bdt_min:g}.", reply_markup=BACK)
                return
            currency = "BDT"
            if amount <= flat_limit:
                fee = flat_fee
            elif amount <= 500:
                fee = round(amount * 0.07, 2)
            elif amount <= 999:
                fee = round(amount * 0.06, 2)
            else:
                fee = round(amount * 0.05, 2)
            if fee >= amount:
                await reply_to_menu(update, "Configured BDT fee must be lower than the withdrawal amount. Contact Admin.", reply_markup=main_menu(update.effective_user.id))
                context.user_data.clear()
                return
            net = round(amount - fee, 2)
            debit_usd = round(amount / rate, 6)
        with db() as con:
            user = con.execute("SELECT balance_usd FROM users WHERE user_id=?", (uid,)).fetchone()
            if not user or float(user["balance_usd"]) + 1e-9 < debit_usd:
                await reply_to_menu(update, "Insufficient balance. Your withdrawal request was not created.", reply_markup=main_menu(update.effective_user.id))
                context.user_data.clear()
                return
            cur = con.execute("UPDATE users SET balance_usd=balance_usd-? WHERE user_id=? AND balance_usd>=?", (debit_usd, uid, debit_usd))
            if cur.rowcount != 1:
                await reply_to_menu(update, "Insufficient balance. Your withdrawal request was not created.", reply_markup=main_menu(update.effective_user.id))
                context.user_data.clear()
                return
            cur = con.execute("INSERT INTO withdrawals(user_id,method,network,destination,amount_usd,currency,gross_amount,fee_amount,net_amount) VALUES(?,?,?,?,?,?,?,?,?)", (uid, method, network, dest, debit_usd, currency, amount, fee, net))
            wid = cur.lastrowid
        context.user_data.clear()
        if currency == "USDT":
            summary = f"Gross: {amount:.2f} USDT\nFee: {fee:.2f} USDT\nNet payout: {net:.2f} USDT\nNetwork: {network}\nWallet: {dest}"
        else:
            summary = f"Gross: ৳{amount:.2f}\nFee: ৳{fee:.2f}\nNet payout: ৳{net:.2f}\nMethod: {method} — {dest}"
        progress = await update.message.reply_text("⏳ WITHDRAWAL PROCESSING\n[░░░░░░░░░░] 0%")
        for percent, bar, pause in (
            (1, "█░░░░░░░░░", 0.35),
            (50, "█████░░░░░", 0.55),
            (90, "█████████░", 0.55),
            (100, "██████████", 0.35),
        ):
            await asyncio.sleep(pause)
            await progress.edit_text(f"⏳ WITHDRAWAL PROCESSING\n[{bar}] {percent}%")
        await progress.edit_text(
            f"✅ Your withdrawal request submitted to Admin.\n"
            f"Withdrawal request #{wid}\nBalance has been reserved.\n{summary}\n"
            "Status: Pending admin review."
        )
        await update.message.reply_text("Choose an option:", reply_markup=main_menu(update.effective_user.id))
        await notify_admin_review(context, f"NEW WITHDRAWAL #{wid}\nUser: {uid}\n{summary}\nBalance debit: {money(debit_usd)} (USD equivalent)", "withdrawal", wid)
        return
    if msg in ("🧪 JOB TRACKER", "JOB TRACKER") and is_admin(uid):
        with db() as con:
            counts = {row["status"]: row["n"] for row in con.execute("SELECT status,COUNT(*) n FROM demo_external_jobs GROUP BY status").fetchall()}
            rows = con.execute("SELECT id,user_id,label,status,created_at,updated_at FROM demo_external_jobs ORDER BY id DESC LIMIT 15").fetchall()
        total = sum(counts.values())
        summary = (
            "🧪 JOB TRACKER — INTERNAL RECORDS\n\n"
            f"Submitted: {total}\nPending: {counts.get('pending',0)}\n"
            f"Processing: {counts.get('processing',0)}\nApproved: {counts.get('approved',0)}\n"
            f"Rejected: {counts.get('rejected',0)}\n\n"
            "Commands:\n/demo_job USER_ID LABEL\n"
            "/demo_status JOB_ID pending|processing|approved|rejected"
        )
        await reply_to_menu(update, summary, reply_markup=ADMIN_MENU)
        for row in rows:
            await reply_to_menu(update, 
                f"Job #{row['id']}\nUser: {row['user_id']}\nLabel: {row['label']}\n"
                f"Status: {row['status'].upper()}\nCreated: {row['created_at']}\nUpdated: {row['updated_at']}"
            )
        return

    if msg in ("🛠️ ADMIN PANEL", "ADMIN PANEL"):
        if not is_admin(uid):
            await reply_to_menu(update, "Access denied.", reply_markup=main_menu(update.effective_user.id))
            return
        await reply_to_menu(update, "ADMIN PANEL\nChoose a queue or use /help for admin commands.", reply_markup=ADMIN_MENU)
        return

    if msg in ("📊 PENDING SUMMARY", "PENDING SUMMARY") and is_admin(uid):
        with db() as con:
            profile_counts = {str(row["profile_type"]).strip().upper(): int(row["n"]) for row in con.execute(
                "SELECT profile_type,COUNT(*) AS n FROM profiles WHERE status='pending' GROUP BY UPPER(profile_type)"
            ).fetchall()}
            facebook_count = int(con.execute(
                "SELECT COUNT(*) FROM facebook_demo_requests WHERE status='pending'"
            ).fetchone()[0])
            member_rows = con.execute("""
                SELECT user_id, UPPER(profile_type) AS category, COUNT(*) AS n,
                       COALESCE(SUM(reward_usd),0) AS reward
                FROM profiles WHERE status='pending'
                GROUP BY user_id, UPPER(profile_type)
                ORDER BY user_id, category LIMIT 100
            """).fetchall()
            facebook_members = con.execute("""
                SELECT user_id, COUNT(*) AS n, COALESCE(SUM(reward_usd),0) AS reward
                FROM facebook_demo_requests WHERE status='pending'
                GROUP BY user_id ORDER BY user_id LIMIT 100
            """).fetchall()
        lines = [
            "📊 PENDING SUMMARY — SEPARATE CATEGORY COUNTS",
            "",
            f"🆕 NEW MAIL: {profile_counts.get('NEW MAIL', 0)}",
            f"📂 OLD MAIL: {profile_counts.get('OLD MAIL', 0)}",
            f"🗓️ 7 DAYS REPORT: {profile_counts.get('7 DAYS REPORT', 0)}",
            f"🍪 FACEBOOK / COOKIES: {facebook_count}",
            "",
            "👥 MEMBER-WISE PENDING BREAKDOWN"
        ]
        for row in member_rows:
            lines.append(f"User {row['user_id']} — {row['category']}: {row['n']} | Reward: {money(row['reward'])}")
        for row in facebook_members:
            lines.append(f"User {row['user_id']} — FACEBOOK / COOKIES: {row['n']} | Reward: {money(row['reward'])}")
        if not member_rows and not facebook_members:
            lines.append("No pending member records.")
        if len(lines) > 45:
            lines = lines[:45] + ["… Showing the first member records; category totals above are complete."]
        await reply_to_menu(update, "\n".join(lines), reply_markup=ADMIN_MENU)
        return
    if msg in ("📘 FACEBOOK ACCOUNT PENDING", "FACEBOOK ACCOUNT PENDING") and is_admin(uid):
        await reply_to_menu(update, 
            "FACEBOOK ACCOUNT PENDING",
            reply_markup=make_reply_keyboard([["🔐 2FA", "🍪 COOKIE"], ["🔙 BACK"]], resize_keyboard=True)
        )
        return
    if msg in ("🔐 2FA", "2FA") and is_admin(uid):
        await reply_to_menu(update, "2FA requests are disabled for now. No real Facebook two-factor data is collected.", reply_markup=ADMIN_MENU)
        return
    if msg in ("🍪 COOKIE", "COOKIE") and is_admin(uid):
        with db() as con:
            facebook_pending_total = int(con.execute("SELECT COUNT(*) FROM facebook_demo_requests WHERE status='pending'").fetchone()[0])
        await reply_to_menu(update,
            f"📘 PENDING FACEBOOK COOKIES — {facebook_pending_total} pending request(s)\nChoose an age group:",
            reply_markup=make_reply_keyboard([
                ["🆕 NEW COOKIE (0-4:59 HOURS)", "🕔 5 HOURS OLD"],
                ["🕛 12 HOURS OLD", "📅 1 DAY OLD"],
                ["📆 4 DAYS OLD", "🗓️ 30 DAYS OLD"],
                ["🔙 BACK"]
            ], resize_keyboard=True)
        )
        return

    pending_facebook_cookie_buckets = {
        "🆕 NEW COOKIE (0-4:59 HOURS)": ("NEW COOKIE", 0, 5 * 3600),
        "🆕 NEW COOKIE": ("NEW COOKIE", 0, 5 * 3600),
        "NEW COOKIE": ("NEW COOKIE", 0, 5 * 3600),
        "🕔 5 HOURS OLD": ("5 HOURS OLD", 5 * 3600, 12 * 3600),
        "5 HOURS OLD": ("5 HOURS OLD", 5 * 3600, 12 * 3600),
        "🕛 12 HOURS OLD": ("12 HOURS OLD", 12 * 3600, 24 * 3600),
        "12 HOURS OLD": ("12 HOURS OLD", 12 * 3600, 24 * 3600),
        "📅 1 DAY OLD": ("1 DAY OLD", 24 * 3600, 4 * 86400),
        "1 DAY OLD": ("1 DAY OLD", 24 * 3600, 4 * 86400),
        "📆 4 DAYS OLD": ("4 DAYS OLD", 4 * 86400, 30 * 86400),
        "4 DAYS OLD": ("4 DAYS OLD", 4 * 86400, 30 * 86400),
        "🗓️ 30 DAYS OLD": ("30 DAYS OLD", 30 * 86400, None),
        "30 DAYS OLD": ("30 DAYS OLD", 30 * 86400, None),
    }
    if is_admin(uid) and msg in pending_facebook_cookie_buckets:
        title, min_age, max_age = pending_facebook_cookie_buckets[msg]
        context.user_data["pending_facebook_cookie_bucket"] = (title, min_age, max_age)
        context.user_data.pop("pending_facebook_cookie_search_waiting", None)
        with db() as con:
            rows = con.execute("""
                SELECT f.id,f.user_id,COALESCE(u.first_name,'') AS first_name,
                       COALESCE(u.username,'') AS username,
                       f.demo_uid,f.demo_full_code,f.reward_usd,f.created_at
                FROM facebook_demo_requests f
                LEFT JOIN users u ON u.user_id=f.user_id
                WHERE f.status='pending'
                  AND (julianday('now')-julianday(f.created_at))*86400 >= ?
                  AND (? IS NULL OR (julianday('now')-julianday(f.created_at))*86400 < ?)
                ORDER BY f.created_at ASC
                LIMIT 100
            """, (min_age, max_age, max_age)).fetchall()
        await reply_to_menu(update,
            f"📘 {title} — {len(rows)} pending Facebook request(s).",
            reply_markup=make_reply_keyboard([["🔎 SEARCH"], ["🔙 BACK"], ["🍪 COOKIE"]], resize_keyboard=True))
        if not rows:
            return
        for row in rows:
            await reply_to_menu(update,
                f"📘 FACEBOOK SAMPLE REQUEST ID {row['id']}\nUser ID / Number: {row['user_id']}\n"
                f"Name: {row['first_name'] or 'Not set'}\nUsername: @{row['username'] or 'Not set'}\n"
                "SAMPLE UID: [tap COPY UID]\nSAMPLE REFERENCE: [tap COPY SAMPLE REF]\n"
                f"Submitted: {row['created_at']}\nAge group: {title}\nReward: {money(row['reward_usd'])}\n"
                "SAMPLE DATA ONLY — NO REAL FACEBOOK COOKIES OR SESSIONS.",
                reply_markup=facebook_demo_review_buttons(row)
            )
        return

    if is_admin(uid) and msg in ("🔎 SEARCH", "SEARCH") and context.user_data.get("pending_facebook_cookie_bucket"):
        context.user_data["pending_facebook_cookie_search_waiting"] = True
        await reply_to_menu(update, "Send the Facebook Request ID or Telegram User ID to search only in this selected age group:", reply_markup=BACK)
        return

    if is_admin(uid) and context.user_data.get("pending_facebook_cookie_search_waiting"):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.pop("pending_facebook_cookie_search_waiting", None)
            context.user_data.pop("pending_facebook_cookie_bucket", None)
            await reply_to_menu(update, "Facebook pending search cancelled.", reply_markup=make_reply_keyboard([["🍪 COOKIE"], ["🔙 BACK"]], resize_keyboard=True))
            return
        try:
            search_number = int(msg.strip())
            if search_number <= 0:
                raise ValueError
        except (ValueError, AttributeError):
            await reply_to_menu(update, "Send a positive numeric Request ID or Telegram User ID.", reply_markup=BACK)
            return
        title, min_age, max_age = context.user_data["pending_facebook_cookie_bucket"]
        context.user_data.pop("pending_facebook_cookie_search_waiting", None)
        with db() as con:
            rows = con.execute("""
                SELECT f.id,f.user_id,COALESCE(u.first_name,'') AS first_name,
                       COALESCE(u.username,'') AS username,
                       f.demo_uid,f.demo_full_code,f.reward_usd,f.created_at
                FROM facebook_demo_requests f
                LEFT JOIN users u ON u.user_id=f.user_id
                WHERE f.status='pending' AND (f.id=? OR f.user_id=?)
                  AND (julianday('now')-julianday(f.created_at))*86400 >= ?
                  AND (? IS NULL OR (julianday('now')-julianday(f.created_at))*86400 < ?)
                ORDER BY f.created_at ASC LIMIT 100
            """, (search_number, search_number, min_age, max_age, max_age)).fetchall()
        if not rows:
            await reply_to_menu(update, f"No pending Facebook request found for #{search_number} in {title}.",
                reply_markup=make_reply_keyboard([["🔎 SEARCH"], ["🔙 BACK"], ["🍪 COOKIE"]], resize_keyboard=True))
            return
        await reply_to_menu(update, f"Found {len(rows)} pending Facebook request(s) in {title}.")
        for row in rows:
            await reply_to_menu(update,
                f"📘 FACEBOOK PENDING — {title} — Request #{row['id']}\n"
                f"User ID: {row['user_id']}\nName: {row['first_name'] or 'Not set'}\n"
                f"Username: @{row['username'] or 'Not set'}\nSample UID: {row['demo_uid']}\n"
                f"Submitted: {row['created_at']}\nReward: {money(row['reward_usd'])}\nFictional sample only.",
                reply_markup=facebook_demo_review_buttons(row))
        await reply_to_menu(update, "Search finished. You can search another ID or return to cookie age groups.",
            reply_markup=make_reply_keyboard([["🔎 SEARCH"], ["🔙 BACK"], ["🍪 COOKIE"]], resize_keyboard=True))
        return

    if msg in ("🔑 SAMPLE PROFILE PASSWORD", "SAMPLE PROFILE PASSWORD") and is_admin(uid):
        context.user_data["facebook_sample_password_waiting"] = True
        current_password = setting("facebook_sample_password", "")
        shown = current_password if current_password else "Not set"
        await reply_to_menu(update, f"Current sample profile password: {shown}\nSend the new fictional sample password (4–64 characters).", reply_markup=BACK)
        return
    if context.user_data.pop("facebook_sample_password_waiting", False) and is_admin(uid):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            await reply_to_menu(update, "Password setup cancelled.", reply_markup=ADMIN_MENU)
            return
        password = msg.strip()
        if not 4 <= len(password) <= 64 or any(ord(ch) < 32 for ch in password):
            context.user_data["facebook_sample_password_waiting"] = True
            await reply_to_menu(update, "Password must be 4–64 characters. Try again.", reply_markup=BACK)
            return
        set_setting("facebook_sample_password", password)
        await reply_to_menu(update, "✅ Fictional sample profile password saved. It will appear in newly generated sample profiles.", reply_markup=ADMIN_MENU)
        return

    if msg in ("💵 FACEBOOK COOKIE PRICE", "FACEBOOK COOKIE PRICE") and is_admin(uid):
        context.user_data["facebook_price_waiting"] = True
        await reply_to_menu(update, f"Current Facebook cookie task price: {money(float(setting('facebook_cookie_price','0.00')))}\nSend the new price in USD:", reply_markup=BACK)
        return
    if context.user_data.pop("facebook_price_waiting", False) and is_admin(uid):
        try:
            price = round(float(msg.replace(",", "")), 2)
            if price < 0:
                raise ValueError()
        except ValueError:
            context.user_data["facebook_price_waiting"] = True
            await reply_to_menu(update, "Enter a valid price (0 or greater).", reply_markup=BACK)
            return
        set_setting("facebook_cookie_price", price)
        await reply_to_menu(update, f"Facebook cookie task price updated: {money(price)}", reply_markup=ADMIN_MENU)
        return

    if msg in ("📝 EDIT TASK", "EDIT TASK") and is_admin(uid):
        context.user_data.clear()
        context.user_data["admin_edit_task_step"] = "task_id"
        with db() as con:
            rows = con.execute("SELECT id,details,reward_usd,max_members FROM published_tasks WHERE status='active' ORDER BY id DESC LIMIT 20").fetchall()
        listing = "\n".join([f"#{r['id']} — {r['details'][:70]} — reward {money(r['reward_usd'])} — slots {r['max_members']}" for r in rows]) or "No active tasks."
        await reply_to_menu(update, listing + "\n\nSend the Task ID to edit.", reply_markup=BACK)
        return
    if msg in ("🗑️ DELETE TASK", "DELETE TASK") and is_admin(uid):
        context.user_data.clear()
        context.user_data["admin_delete_task"] = True
        await reply_to_menu(update, "Send the Task ID to deactivate. This hides it from members but preserves history.", reply_markup=BACK)
        return
    if context.user_data.get("admin_delete_task") and is_admin(uid):
        if not msg.isdigit():
            await reply_to_menu(update, "Send a numeric Task ID.", reply_markup=BACK)
            return
        with db() as con:
            cur = con.execute("UPDATE published_tasks SET status='deleted' WHERE id=? AND status='active'", (int(msg),))
        context.user_data.clear()
        await reply_to_menu(update, "Task deactivated." if cur.rowcount else "Active task not found.", reply_markup=ADMIN_MENU)
        return
    edit_step = context.user_data.get("admin_edit_task_step")
    if edit_step and is_admin(uid):
        if edit_step == "task_id":
            if not msg.isdigit():
                await reply_to_menu(update, "Send a numeric Task ID.", reply_markup=BACK)
                return
            with db() as con:
                task = con.execute("SELECT id FROM published_tasks WHERE id=? AND status='active'", (int(msg),)).fetchone()
            if not task:
                await reply_to_menu(update, "Active task not found. Send another ID.", reply_markup=BACK)
                return
            context.user_data["admin_edit_task_id"] = int(msg)
            context.user_data["admin_edit_task_step"] = "field"
            await reply_to_menu(update, "Choose what to edit: INSTRUCTIONS, REWARD, or MAX MEMBERS.", reply_markup=make_reply_keyboard([["📄 INSTRUCTIONS", "🎁 REWARD"], ["👥 MAX MEMBERS", "🔙 BACK"]], resize_keyboard=True))
            return
        if edit_step == "field":
            fields = {"📄 INSTRUCTIONS": "details", "🎁 REWARD": "reward_usd", "👥 MAX MEMBERS": "max_members"}
            field = fields.get(msg)
            if not field:
                await reply_to_menu(update, "Choose INSTRUCTIONS, REWARD, or MAX MEMBERS.", reply_markup=BACK)
                return
            context.user_data["admin_edit_task_field"] = field
            context.user_data["admin_edit_task_step"] = "value"
            await reply_to_menu(update, "Send the new value:", reply_markup=BACK)
            return
        if edit_step == "value":
            task_id = context.user_data["admin_edit_task_id"]
            field = context.user_data["admin_edit_task_field"]
            try:
                if field == "details":
                    value = msg[:2000]
                    if not value.strip(): raise ValueError()
                elif field == "reward_usd":
                    value = round(float(msg), 2)
                    if value <= 0: raise ValueError()
                else:
                    value = int(msg)
                    if value < 1: raise ValueError()
            except ValueError:
                await reply_to_menu(update, "Invalid value. Please try again.", reply_markup=BACK)
                return
            with db() as con:
                if field == "max_members":
                    taken = con.execute("SELECT COUNT(*) n FROM task_claims WHERE task_id=? AND status='approved'", (task_id,)).fetchone()["n"]
                    if value < taken:
                        await reply_to_menu(update, f"Maximum members cannot be below the {taken} existing claims.", reply_markup=BACK)
                        return
                con.execute(f"UPDATE published_tasks SET {field}=? WHERE id=? AND status='active'", (value, task_id))
            context.user_data.clear()
            await reply_to_menu(update, f"Task #{task_id} updated.", reply_markup=ADMIN_MENU)
            return
    if msg in ("➕ ADD TASK", "ADD TASK") and is_admin(uid):
        context.user_data.clear()
        context.user_data["task_builder_step"] = "description"
        save_task_draft(uid, context.user_data)
        await reply_to_menu(update, "Send the task instructions/description in one message:", reply_markup=BACK)
        return
    if msg in ("📢 BROADCAST", "BROADCAST") and is_admin(uid):
        context.user_data.clear()
        context.user_data["broadcast_waiting_text"] = True
        context.user_data["broadcast_waiting_media"] = True
        await reply_to_menu(update, "Send broadcast text, or send a photo/video with caption. For media, send it directly now.", reply_markup=BACK)
        return
    if context.user_data.pop("broadcast_waiting_text", False) and is_admin(uid):
        text_to_send = msg[:4000]
        context.user_data.clear()
        with db() as con:
            recipients = [r["user_id"] for r in con.execute("SELECT user_id FROM users").fetchall()]
        sent = failed = 0
        for target in recipients:
            try:
                await context.bot.send_message(target, text_to_send)
                sent += 1
            except Exception:
                failed += 1
        await reply_to_menu(update, f"Broadcast complete. Delivered: {sent}; failed: {failed}.", reply_markup=ADMIN_MENU)
        return
    if msg in ("📧 PENDING GMAIL", "PENDING GMAIL", "📨 PENDING PROFILES", "PENDING PROFILES") and is_admin(uid):
        with db() as con:
            counts = {str(row["profile_type"]).strip().upper(): int(row["n"]) for row in con.execute(
                "SELECT profile_type,COUNT(*) AS n FROM profiles WHERE status='pending' GROUP BY UPPER(profile_type)"
            ).fetchall()}
        await reply_to_menu(update,
            "📧 PENDING GMAIL — SEPARATE PENDING COUNTS\n"
            f"NEW MAIL: {counts.get('NEW MAIL', 0)} | OLD MAIL: {counts.get('OLD MAIL', 0)} | 7 DAYS REPORT: {counts.get('7 DAYS REPORT', 0)}\n"
            "Choose a category:",
            reply_markup=make_reply_keyboard([
                ["🆕 NEW MAIL", "📂 OLD MAIL"],
                ["🗓️ 7 DAYS REPORT"],
                ["🔙 BACK"]
            ], resize_keyboard=True)
        )
        return
    if is_admin(uid) and msg in ("🆕 NEW MAIL", "NEW MAIL"):
        await reply_to_menu(update, "🆕 NEW MAIL — Choose an age range:",
            reply_markup=make_reply_keyboard([
                ["🆕 0 MIN - 4:59 HOURS"],
                ["🕔 5 HOURS - 23:59 HOURS"],
                ["📅 1 DAY - 15 DAYS"],
                ["📆 16 DAYS AND OLDER"],
                ["🔙 BACK"]
            ], resize_keyboard=True))
        return

    # Search pending mail by user ID inside the selected age bucket.
    pending_mail_buckets = {
        "🆕 0 MIN - 4:59 HOURS": ("NEW MAIL", 0, 5 * 3600),
        "0 MIN - 4:59 HOURS": ("NEW MAIL", 0, 5 * 3600),
        "🕔 5 HOURS - 23:59 HOURS": ("NEW MAIL", 5 * 3600, 24 * 3600),
        "5 HOURS - 23:59 HOURS": ("NEW MAIL", 5 * 3600, 24 * 3600),
        "📅 1 DAY - 15 DAYS": ("NEW MAIL", 24 * 3600, 16 * 86400),
        "1 DAY - 15 DAYS": ("NEW MAIL", 24 * 3600, 16 * 86400),
        "📆 16 DAYS AND OLDER": ("NEW MAIL", 16 * 86400, None),
        "📆 16 DAYS - 30 DAYS": ("NEW MAIL", 16 * 86400, None),
        "16 DAYS AND OLDER": ("NEW MAIL", 16 * 86400, None),
        "16 DAYS - 30 DAYS": ("NEW MAIL", 16 * 86400, 31 * 86400),
    }
    pending_mail_keyboard = make_reply_keyboard([
        ["🆕 0 MIN - 4:59 HOURS"],
        ["🕔 5 HOURS - 23:59 HOURS"],
        ["📅 1 DAY - 15 DAYS"],
        ["📆 16 DAYS AND OLDER"],
        ["🔙 BACK"]
    ], resize_keyboard=True)

    if is_admin(uid) and msg in pending_mail_buckets:
        title, min_age, max_age = pending_mail_buckets[msg]
        context.user_data["pending_mail_search_bucket"] = (title, min_age, max_age, "NEW MAIL")
        context.user_data.pop("pending_mail_search_waiting_id", None)
        with db() as con:
            rows = con.execute("""
                SELECT p.id,p.user_id,p.display_name,COALESCE(u.first_name,'') AS first_name,
                       COALESCE(u.username,'') AS username,
                       p.demo_password,p.created_at,p.reward_usd,p.profile_type
                FROM profiles p
                LEFT JOIN users u ON u.user_id=p.user_id
                WHERE p.status='pending' AND UPPER(p.profile_type)='NEW MAIL'
                  AND (julianday('now')-julianday(p.created_at))*86400 >= ?
                  AND (? IS NULL OR (julianday('now')-julianday(p.created_at))*86400 < ?)
                ORDER BY p.created_at ASC
                LIMIT 100
            """, (min_age, max_age, max_age)).fetchall()
        await reply_to_menu(update, 
            f"📧 {title} — {len(rows)} pending record(s)" if rows else f"📧 {title} — No pending mail in this time range.",
            reply_markup=make_reply_keyboard([["🔎 SEARCH"], ["🔙 BACK"]], resize_keyboard=True)
        )
        for index, r in enumerate(rows):
            await reply_to_menu(update, 
                f"📧 PENDING ORDER — {title}\n"
                f"Order ID: #{r['id']}\nSource / Type: {r['profile_type']}\n"
                f"Reward: {money(r['reward_usd'])}\nUser ID: {r['user_id']}\n"
                f"Profile Name: {r['display_name'] or 'Not set'}\nMember: {r['first_name'] or 'Not set'}\nUsername: @{r['username'] or 'Not set'}\n"
                f"Submitted: {r['created_at']}\n"
                "Fictional sample record only — not a real Gmail account.",
                reply_markup=profile_review_buttons(r)
            )
        return

    if is_admin(uid) and msg in ("📂 OLD MAIL", "OLD MAIL"):
        await reply_to_menu(update, "📂 OLD MAIL — Choose an age range:",
            reply_markup=make_reply_keyboard([
                ["📂 0 MIN - 4:59 HOURS"],
                ["🕔 5 HOURS - 23:59 HOURS"],
                ["📅 1 DAY - 15 DAYS"],
                ["📆 16 DAYS AND OLDER"],
                ["🔙 BACK"]
            ], resize_keyboard=True))
        return

    old_mail_buckets = {
        "📂 0 MIN - 4:59 HOURS": ("OLD MAIL", 0, 5 * 3600),
        "OLD 0 MIN - 4:59 HOURS": ("OLD MAIL", 0, 5 * 3600),
        "📂 OLD 5 HOURS - 23:59 HOURS": ("OLD MAIL", 5 * 3600, 24 * 3600),
        "📂 OLD 1 DAY - 15 DAYS": ("OLD MAIL", 24 * 3600, 16 * 86400),
        "📂 OLD 16 DAYS - 30 DAYS": ("OLD MAIL", 16 * 86400, 31 * 86400),
    }
    old_mail_keyboard = make_reply_keyboard([
        ["📂 0 MIN - 4:59 HOURS"],
        ["📂 OLD 5 HOURS - 23:59 HOURS"],
        ["📂 OLD 1 DAY - 15 DAYS"],
        ["📂 OLD 16 DAYS - 30 DAYS"],
        ["🔙 BACK"]
    ], resize_keyboard=True)

    if is_admin(uid) and msg in old_mail_buckets:
        title, min_age, max_age = old_mail_buckets[msg]
        context.user_data["pending_mail_search_bucket"] = (title, min_age, max_age, "OLD MAIL")
        context.user_data.pop("pending_mail_search_waiting_id", None)
        with db() as con:
            rows = con.execute("""
                SELECT p.id,p.user_id,p.display_name,COALESCE(u.first_name,'') AS first_name,
                       COALESCE(u.username,'') AS username,
                       p.demo_password,p.demo_email,p.old_mail_age_days,p.old_mail_twofa_enabled,p.old_mail_demo_code,p.created_at,p.reward_usd,p.profile_type
                FROM profiles p LEFT JOIN users u ON u.user_id=p.user_id
                WHERE p.status='pending' AND UPPER(p.profile_type)='OLD MAIL'
                  AND (julianday('now')-julianday(p.created_at))*86400 >= ?
                  AND (? IS NULL OR (julianday('now')-julianday(p.created_at))*86400 < ?)
                ORDER BY p.created_at ASC LIMIT 100
            """, (min_age, max_age, max_age)).fetchall()
        await reply_to_menu(update,
            f"📂 OLD MAIL — {title} — {len(rows)} pending record(s)" if rows else f"📂 OLD MAIL — {title} — No pending mail in this time range.",
            reply_markup=make_reply_keyboard([["🔎 SEARCH"], ["🔙 BACK"], ["📂 OLD MAIL"]], resize_keyboard=True))
        for r in rows:
            await reply_to_menu(update,
                f"📂 PENDING OLD MAIL — {title} — #{r['id']}\nReward: {money(r['reward_usd'])}\nUser ID: {r['user_id']}\n"
                f"Profile Name: {r['display_name'] or 'Not set'}\nDemo Mail: {r['demo_email'] or 'Not set'}\nAccount Age: {r['old_mail_age_days']} days\n"
                f"2FA: {'YES' if r['old_mail_twofa_enabled'] else 'NO'}\nDemo 2FA Code: {r['old_mail_demo_code'] or 'N/A'}\n"
                f"Member: {r['first_name'] or 'Not set'}\nUsername: @{r['username'] or 'Not set'}\nSubmitted: {r['created_at']}",
                reply_markup=profile_review_buttons(r))
        return

    # 7 DAYS REPORT has its own age buckets and only reads 7 DAYS REPORT records.
    if is_admin(uid) and msg in ("🗓️ 7 DAYS REPORT", "7 DAYS REPORT"):
        await reply_to_menu(update, "🗓️ 7 DAYS REPORT — Choose an age range:",
            reply_markup=make_reply_keyboard([
                ["🗓️ 7D 0 MIN - 4:59 HOURS"],
                ["🗓️ 7D 5 HOURS - 23:59 HOURS"],
                ["🗓️ 7D 1 DAY - 15 DAYS"],
                ["🗓️ 7D 16 DAYS - 30 DAYS"],
                ["🔙 BACK"]
            ], resize_keyboard=True))
        return

    seven_day_buckets = {
        "🗓️ 7D 0 MIN - 4:59 HOURS": ("7 DAYS REPORT", 0, 5 * 3600),
        "🗓️ 7D 5 HOURS - 23:59 HOURS": ("7 DAYS REPORT", 5 * 3600, 24 * 3600),
        "🗓️ 7D 1 DAY - 15 DAYS": ("7 DAYS REPORT", 24 * 3600, 16 * 86400),
        "🗓️ 7D 16 DAYS - 30 DAYS": ("7 DAYS REPORT", 16 * 86400, 31 * 86400),
    }
    if is_admin(uid) and msg in seven_day_buckets:
        title, min_age, max_age = seven_day_buckets[msg]
        context.user_data["pending_mail_search_bucket"] = (title, min_age, max_age, "7 DAYS REPORT")
        context.user_data.pop("pending_mail_search_waiting_id", None)
        with db() as con:
            rows = con.execute("""
                SELECT p.id,p.user_id,p.display_name,COALESCE(u.first_name,'') AS first_name,
                       COALESCE(u.username,'') AS username,
                       p.demo_password,p.created_at,p.reward_usd,p.profile_type
                FROM profiles p LEFT JOIN users u ON u.user_id=p.user_id
                WHERE p.status='pending' AND UPPER(p.profile_type)='7 DAYS REPORT'
                  AND (julianday('now')-julianday(p.created_at))*86400 >= ?
                  AND (julianday('now')-julianday(p.created_at))*86400 < ?
                ORDER BY p.created_at ASC LIMIT 100
            """, (min_age, max_age)).fetchall()
        await reply_to_menu(update,
            f"🗓️ 7 DAYS REPORT — {title} — {len(rows)} pending record(s)" if rows else f"🗓️ 7 DAYS REPORT — {title} — No pending reports in this time range.",
            reply_markup=make_reply_keyboard([["🔎 SEARCH"], ["🔙 BACK"], ["🗓️ 7 DAYS REPORT"]], resize_keyboard=True))
        for r in rows:
            await reply_to_menu(update,
                f"🗓️ PENDING REPORT — {title} — #{r['id']}\nReward: {money(r['reward_usd'])}\nUser ID: {r['user_id']}\n"
                f"Profile Name: {r['display_name'] or 'Not set'}\nMember: {r['first_name'] or 'Not set'}\nUsername: @{r['username'] or 'Not set'}\n"
                f"Submitted: {r['created_at']}",
                reply_markup=profile_review_buttons(r))
        return

    # Search remains available after the automatic age-bucket listing.
    if is_admin(uid) and msg in ("🔎 SEARCH", "SEARCH"):
        if not context.user_data.get("pending_mail_search_bucket"):
            await reply_to_menu(update, "Choose one of the four Pending Gmail age groups first.", reply_markup=pending_mail_keyboard)
            return
        context.user_data["pending_mail_search_waiting_id"] = True
        await reply_to_menu(update, "Send the numeric User ID to search in this age group:", reply_markup=BACK)
        return

    if is_admin(uid) and context.user_data.get("pending_mail_search_waiting_id"):
        if msg in ("🔙 BACK", "BACK", "CANCEL"):
            context.user_data.pop("pending_mail_search_waiting_id", None)
            context.user_data.pop("pending_mail_search_bucket", None)
            await reply_to_menu(update, "Pending Gmail search cancelled.", reply_markup=pending_mail_keyboard)
            return
        try:
            target_user_id = int(msg.strip())
            if target_user_id <= 0:
                raise ValueError
        except (ValueError, AttributeError):
            await reply_to_menu(update, "Invalid User ID. Send numbers only, or press BACK.", reply_markup=BACK)
            return

        title, min_age, max_age, profile_type = context.user_data["pending_mail_search_bucket"]
        context.user_data.pop("pending_mail_search_waiting_id", None)
        with db() as con:
            rows = con.execute("""
                SELECT p.id,p.user_id,p.display_name,COALESCE(u.username,'') AS username,
                       p.demo_password,p.created_at,p.reward_usd,p.profile_type
                FROM profiles p
                LEFT JOIN users u ON u.user_id=p.user_id
                WHERE p.status='pending' AND (?='ALL' OR UPPER(p.profile_type)=?)
                  AND p.user_id=?
                  AND (julianday('now')-julianday(p.created_at))*86400 >= ?
                  AND (? IS NULL OR (julianday('now')-julianday(p.created_at))*86400 < ?)
                ORDER BY p.created_at ASC
                LIMIT 100
            """, (profile_type, profile_type, target_user_id, min_age, max_age, max_age)).fetchall()
        if not rows:
            await reply_to_menu(update, 
                f"No pending fictional sample mail found for User ID {target_user_id} in {title}.",
                reply_markup=make_reply_keyboard([["🔎 SEARCH"], ["🔙 BACK"]], resize_keyboard=True)
            )
            return
        await reply_to_menu(update, 
            f"Found {len(rows)} pending record(s) for User ID {target_user_id} in {title}."
        )
        for r in rows:
            await reply_to_menu(update, 
                f"📧 PENDING ORDER — {title}\nOrder ID: #{r['id']}\n"
                f"Source / Type: {r['profile_type']}\nReward: {money(r['reward_usd'])}\n"
                f"User ID: {r['user_id']}\nProfile Name: {r['display_name'] or 'Not set'}\nUsername: @{r['username'] or 'Not set'}\n"
                f"Submitted: {r['created_at']}\n"
                "Fictional sample record only — not a real Gmail account.",
                reply_markup=profile_review_buttons(r)
            )
        await reply_to_menu(update, 
            "Search finished. You can search another User ID or go back to the age groups.",
            reply_markup=make_reply_keyboard([["🔎 SEARCH"], ["🔙 BACK"]], resize_keyboard=True)
        )
        return

    if is_admin(uid) and msg in ("📸 SEND SCREENSHOT PROOF", "SEND SCREENSHOT PROOF"):
        wid = context.user_data.get("awaiting_withdrawal_proof_choice")
        if not wid:
            await reply_to_menu(update, "No withdrawal is waiting for payment confirmation.", reply_markup=ADMIN_MENU)
            return
        context.user_data.pop("awaiting_withdrawal_proof_choice", None)
        context.user_data["awaiting_withdrawal_proof_photo"] = wid
        await reply_to_menu(update, f"Send the payment screenshot for withdrawal #{wid} as a photo.", reply_markup=BACK)
        return

    if is_admin(uid) and msg in ("❌ NO SCREENSHOT", "NO SCREENSHOT"):
        wid = context.user_data.get("awaiting_withdrawal_proof_choice")
        if not wid:
            await reply_to_menu(update, "No withdrawal is waiting for confirmation.", reply_markup=ADMIN_MENU)
            return
        with db() as con:
            row = con.execute(
                "SELECT user_id,method,amount_usd,currency,net_amount FROM withdrawals WHERE id=? AND status='pending'",
                (wid,)
            ).fetchone()
            changed = con.execute(
                "UPDATE withdrawals SET status='approved',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",
                (uid, wid)
            ) if row else None
        context.user_data.pop("awaiting_withdrawal_proof_choice", None)
        if not row or not changed or changed.rowcount != 1:
            await reply_to_menu(update, "This withdrawal is no longer pending.", reply_markup=ADMIN_MENU)
            return
        wallet_name = row["method"] or row["currency"]
        user_text = (
            f"✅ WITHDRAWAL CONFIRMED\n\n"
            f"Your withdrawal #{wid} has been confirmed.\n"
            f"Please check your {wallet_name} wallet for the balance.\n\n"
            f"Amount received: {row['net_amount']:.2f} {row['currency']}"
        )
        await notify_user(context, row["user_id"], user_text)
        await reply_to_menu(update, f"✅ Withdrawal #{wid} approved. Confirmation sent without screenshot.", reply_markup=ADMIN_MENU)
        return

    if msg in ("🧩 PENDING TASKS", "PENDING TASKS") and is_admin(uid):
        with db() as con:
            rows = con.execute("SELECT id,task_id,user_id,submitted_at FROM task_submissions WHERE status='pending' ORDER BY id LIMIT 20").fetchall()
        if not rows:
            await reply_to_menu(update, "No pending task proofs.", reply_markup=ADMIN_MENU)
        for r in rows:
            await reply_to_menu(update, 
                f"Submission #{r['id']} | Task #{r['task_id']} | Member {r['user_id']}\nSubmitted: {r['submitted_at']}\nUse /view_proof {r['id']} to inspect the proof.",
                reply_markup=review_buttons("submission", r["id"])
            )
        return
    if msg in ("💸 PENDING WITHDRAWAL", "PENDING WITHDRAWAL", "💸 WITHDRAWAL REQUESTS", "💸 WITHDRAWALS", "WITHDRAWALS") and is_admin(uid):
        await reply_to_menu(update, "💸 PENDING WITHDRAWAL\nChoose payment category:", reply_markup=make_reply_keyboard([["🇧🇩 BANGLADESH", "₮ USDT"], ["🔙 BACK"]], resize_keyboard=True))
        return
    if msg in ("🇧🇩 BANGLADESH", "BANGLADESH PENDING") and is_admin(uid):
        currency_filter = "BDT"
        section_title = "Bangladesh withdrawals"
    elif msg in ("₮ USDT", "USDT PENDING") and is_admin(uid):
        currency_filter = "USDT"
        section_title = "USDT withdrawals"
    else:
        currency_filter = None
    if currency_filter and is_admin(uid):
        with db() as con:
            rows = con.execute("SELECT w.id,w.user_id,u.first_name,u.username,w.method,w.network,w.destination,w.amount_usd,w.currency,w.gross_amount,w.fee_amount,w.net_amount FROM withdrawals w LEFT JOIN users u ON u.user_id=w.user_id WHERE w.status='pending' AND w.currency=? ORDER BY w.id LIMIT 50", (currency_filter,)).fetchall()
        if not rows:
            await reply_to_menu(update, f"No pending {section_title.lower()}.", reply_markup=ADMIN_MENU)
            return
        for r in rows:
            destination_title = "USDT Address" if r["currency"] == "USDT" else f"{r['method']} Number"
            await reply_to_menu(update, 
                f"Withdrawal #{r['id']} | {r['first_name'] or 'Member'} (@{r['username'] or 'no_username'}) | ID {r['user_id']}\n"
                f"{destination_title}: {r['destination']}\nNetwork: {r['network'] or 'N/A'}\n"
                f"Amount: {r['gross_amount']:.2f} {r['currency']} | Fee: {r['fee_amount']:.2f} {r['currency']} | Net: {r['net_amount']:.2f} {r['currency']}",
                reply_markup=withdrawal_review_buttons(r)
            )
        return
    if msg in ("⚙️ SETTINGS", "SETTINGS") and is_admin(uid):
        await reply_to_menu(update, 
            "ADMIN SETTINGS\n"
            f"USD rate: ৳{float(setting('usd_rate','120')):g}\n"
            f"USDT minimum: {float(setting('usdt_minimum','1.10')):g}\n"
            f"USDT fee: {float(setting('usdt_fee','0.10')):g}\n"
            f"BDT minimum: ৳{float(setting('bdt_minimum','55')):g}\n"
            f"BDT fee ৳55–৳100: ৳{float(setting('bdt_flat_fee','5')):g} flat\n"
            "BDT fee ৳101–৳500: 7%\n"
            "BDT fee ৳501–৳999: 6%\n"
            "BDT fee ৳1,000+: 5%\n"
            f"Referral bonus: ৳{float(setting('referral_bonus_bdt','1')):g}\n"
            f"Referral commission: {float(setting('referral_commission_percent','2')):g}%\n"
            f"NEW MAIL price: {money(float(setting('new_mail_price', '0.17').strip() or 0.17))}\n\n"
            "Use /setrate, /setwithdrawsetting KEY VALUE, /setrefbonus, /setrefcommission, /setnewmailprice AMOUNT.",
            reply_markup=ADMIN_MENU
        )
        return
    if msg in ("👥 MEMBERS", "MEMBERS") and is_admin(uid):
        with db() as con:
            total = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
            rows = con.execute("SELECT user_id,username,first_name,balance_usd FROM users ORDER BY created_at DESC LIMIT 20").fetchall()
        rate = current_usd_rate()
        listing = "\n".join([
            f"{r['first_name'] or 'Member'} (@{r['username'] or 'no_username'}) — ID {r['user_id']} — {balance_pair(r['balance_usd'], rate)}"
            for r in rows
        ])
        await reply_to_menu(update, 
            f"Registered members: {total}\nLatest 20 members (current rate: 1 USD = ৳{rate:g}):\n{listing}",
            reply_markup=ADMIN_MENU
        )
        return
    await reply_to_menu(
        update,
        "Sorry, I can't understand that message or button. Please use only the buttons shown in this bot's menu.\n\n"
        "বুঝতে অসুবিধা হচ্ছে। দয়া করে বটের মেনুতে থাকা বাটনগুলো ব্যবহার করুন। "
        "বট আবার চালু করতে /start লিখুন।",
        reply_markup=main_menu(update.effective_user.id)
    )

async def admin_only(update):
    if not is_admin(update.effective_user.id):
        await reply_to_context(update.message, "Access denied.")
        return False
    return True

async def setrate(update, context):
    if not await admin_only(update): return
    try:
        rate = float(context.args[0])
        if rate <= 0: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /setrate 120")
        return
    set_setting("usd_rate", rate)
    await reply_to_context(update.message, f"USD rate updated: 1 USD = ৳{rate:g}")

async def setminimum(update, context):
    if not await admin_only(update): return
    try:
        amount = float(context.args[0])
        if amount <= 0: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /setminimum 1")
        return
    set_setting("minimum_withdrawal", amount)
    await reply_to_context(update.message, f"Minimum withdrawal set to {money(amount)}")

async def giftcard(update, context):
    if not await admin_only(update): return
    try:
        amount = round(float(context.args[0]), 2)
        if amount <= 0: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /giftcard 5")
        return
    code = "SMGC-" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(12))
    with db() as con:
        con.execute("INSERT INTO gift_cards(code,amount_usd) VALUES(?,?)", (code, amount))
    await reply_to_context(update.message, f"Gift card created: {code}\nValue: {money(amount)}")

async def credit(update, context):
    if not await admin_only(update): return
    try:
        target, amount = int(context.args[0]), round(float(context.args[1]), 2)
        if amount <= 0: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /credit USER_ID 2.50")
        return
    with db() as con:
        exists = con.execute("SELECT 1 FROM users WHERE user_id=?", (target,)).fetchone()
        if not exists:
            await reply_to_context(update.message, "User not found.")
            return
        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (amount, target))
    await reply_to_context(update.message, f"Credited {money(amount)} to user {target}.")

async def demo_job(update, context):
    """Create a fictional internal test record only; no real mailbox or external job is created."""
    if not await admin_only(update): return
    try:
        target = int(context.args[0])
        label = " ".join(context.args[1:]).strip() or "Job"
        if target <= 0: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /demo_job USER_ID LABEL")
        return
    with db() as con:
        if not con.execute("SELECT 1 FROM users WHERE user_id=?", (target,)).fetchone():
            await reply_to_context(update.message, "User not found.")
            return
    slug = "".join(ch.lower() for ch in label if ch.isalnum())[:18] or "demo"
    demo_password = demo_profile_password()  # one-time demo value; never persisted
    with db() as con:
        cur = con.execute(
            "INSERT INTO demo_external_jobs(user_id,label,demo_email,status) VALUES(?,?,?,'pending')",
            (target, label[:80], "")
        )
        job_id = cur.lastrowid
    demo_pair = f"Password: {demo_password}"
    await reply_to_context(update.message, 
        f"Job #{job_id} created for user {target}.\n"
        f"Sample form value: {demo_pair}\nStatus: PENDING.\n"
        "Internal test record only. Nothing was submitted to Xgodo or Google."
    )
    await notify_user(
        context, target,
        f"Your internal record #{job_id} was created.\n{demo_pair}\nStatus: PENDING.\n"
        "This is fictional test data only."
    )

async def demo_status(update, context):
    if not await admin_only(update): return
    try:
        job_id = int(context.args[0])
        status = context.args[1].strip().lower()
        if status not in {"pending","processing","approved","rejected"}: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /demo_status JOB_ID pending|processing|approved|rejected")
        return
    with db() as con:
        row = con.execute("SELECT user_id FROM demo_external_jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            await reply_to_context(update.message, "Job not found.")
            return
        con.execute("UPDATE demo_external_jobs SET status=?,updated_at=CURRENT_TIMESTAMP,updated_by=? WHERE id=?", (status,update.effective_user.id,job_id))
    await reply_to_context(update.message, f"Job #{job_id} updated: {status.upper()}.")
    await notify_user(context, row["user_id"], f"Your job #{job_id} status is now {status.upper()}.")


async def my_demo_jobs(update, context):
    """Show a member only their own fictional internal job records."""
    uid = update.effective_user.id
    with db() as con:
        rows = con.execute(
            "SELECT id,label,status,created_at,updated_at "
            "FROM demo_external_jobs WHERE user_id=? ORDER BY id DESC LIMIT 20",
            (uid,)
        ).fetchall()
    if not rows:
        await reply_to_context(update.message, 
            "You have no internal records yet. These are fictional test records only."
        )
        return
    details = "\n\n".join(
        f"Record #{r['id']} — {r['label']}\n"
        f"Status: {r['status'].upper()}\n"
        f"Created: {r['created_at']} | Updated: {r['updated_at']}"
        for r in rows
    )
    await reply_to_context(update.message, 
        "YOUR INTERNAL RECORDS\n\n" + details +
        "\n\nFictional test data only. Nothing is submitted to Xgodo or Google."
    )


async def approve_profile(update, context):
    if not await admin_only(update): return
    try: pid = int(context.args[0])
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /approve_profile ID"); return
    with db() as con:
        row = con.execute("SELECT user_id,reward_usd FROM profiles WHERE id=? AND status='pending'", (pid,)).fetchone()
        if not row:
            cur = None
        else:
            cur = con.execute("UPDATE profiles SET status='approved',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (update.effective_user.id, pid))
            if cur.rowcount == 1:
                reward = float(row["reward_usd"] or 0)
                con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (reward, row["user_id"]))
                apply_referral_commission(con, context, row["user_id"], "profile", pid, reward)
    approved = bool(cur and cur.rowcount == 1)
    await reply_to_context(update.message, f"Profile approved and {money(reward)} credited." if approved else "Pending profile not found.")
    if approved:
        await notify_user(context, row["user_id"], f"Your profile request #{pid} has been approved. {money(reward)} has been added to your wallet.")

async def reject_profile(update, context):
    if not await admin_only(update): return
    try: pid = int(context.args[0])
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /reject_profile ID"); return
    with db() as con:
        cur = con.execute("UPDATE profiles SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (update.effective_user.id, pid))
    await reply_to_context(update.message, "Profile rejected." if cur.rowcount else "Pending profile not found.")
    if cur.rowcount:
        with db() as con:
            row = con.execute("SELECT user_id FROM profiles WHERE id=?", (pid,)).fetchone()
        await notify_user(context, row["user_id"], f"Your virtual profile request #{pid} was rejected.")

async def approve_task(update, context):
    if not await admin_only(update): return
    try:
        tid, reward = int(context.args[0]), round(float(context.args[1]), 2)
        if reward < 0: raise ValueError()
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /approve_task ID REWARD_USD"); return
    with db() as con:
        row = con.execute("SELECT user_id FROM tasks WHERE id=? AND status='pending'", (tid,)).fetchone()
        if not row:
            await reply_to_context(update.message, "Pending task not found."); return
        changed = con.execute("UPDATE tasks SET status='approved',reward_usd=?,reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (reward, update.effective_user.id, tid))
        if changed.rowcount != 1:
            await reply_to_context(update.message, "This task has already been reviewed."); return
        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (reward, row["user_id"]))
        apply_referral_commission(con, context, row["user_id"], "task", tid, reward)
    await reply_to_context(update.message, f"Task approved and {money(reward)} credited.")
    await notify_user(context, row["user_id"], f"Your task #{tid} was approved. {money(reward)} has been added to your wallet.")

async def reject_task(update, context):
    if not await admin_only(update): return
    try: tid = int(context.args[0])
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /reject_task ID"); return
    with db() as con:
        cur = con.execute("UPDATE tasks SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (update.effective_user.id, tid))
    await reply_to_context(update.message, "Task rejected." if cur.rowcount else "Pending task not found.")
    if cur.rowcount:
        with db() as con:
            row = con.execute("SELECT user_id FROM tasks WHERE id=?", (tid,)).fetchone()
        await notify_user(context, row["user_id"], f"Your task request #{tid} was rejected.")

async def approve_withdraw(update, context):
    if not await admin_only(update): return
    try: wid = int(context.args[0])
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /approve_withdraw ID"); return
    with db() as con:
        cur = con.execute("UPDATE withdrawals SET status='approved',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (update.effective_user.id, wid))
    await reply_to_context(update.message, "Withdrawal marked approved. Process payment manually." if cur.rowcount else "Pending withdrawal not found.")
    if cur.rowcount:
        with db() as con:
            row = con.execute("SELECT user_id,amount_usd FROM withdrawals WHERE id=?", (wid,)).fetchone()
        await notify_user(context, row["user_id"], f"Your withdrawal #{wid} was approved for processing. Gross: {row['gross_amount']:.2f} {row['currency']}; fee: {row['fee_amount']:.2f}; net: {row['net_amount']:.2f}. Payment is not confirmed until sent.")

async def reject_withdraw(update, context):
    if not await admin_only(update): return
    try: wid = int(context.args[0])
    except (IndexError, ValueError):
        await reply_to_context(update.message, "Usage: /reject_withdraw ID"); return
    with db() as con:
        row = con.execute("SELECT user_id,amount_usd,currency,gross_amount,fee_amount,net_amount FROM withdrawals WHERE id=? AND status='pending'", (wid,)).fetchone()
        if not row:
            await reply_to_context(update.message, "Pending withdrawal not found."); return
        changed = con.execute("UPDATE withdrawals SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'", (update.effective_user.id, wid))
        if changed.rowcount != 1:
            await reply_to_context(update.message, "This withdrawal has already been reviewed."); return
        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (row["amount_usd"], row["user_id"]))
    await reply_to_context(update.message, "Withdrawal rejected and balance refunded.")
    await notify_user(context, row["user_id"], f"Your withdrawal #{wid} was rejected. {money(row['amount_usd'])} has been refunded to your wallet.")

async def balance_cmd(update, context):
    remember_user(update)
    await show_wallet(update, update.effective_user.id)

async def remind_admins_about_old_pending_reports(application):
    """Send one reminder for each 7-day report still pending after 10 days."""
    while True:
        try:
            with db() as con:
                rows = con.execute(
                    "SELECT id, user_id, profile_code, reward_usd, created_at "
                    "FROM profiles WHERE profile_type='7 DAYS REPORT' "
                    "AND status='pending' AND admin_reminded_at IS NULL "
                    "AND created_at <= datetime('now', '-10 days') ORDER BY id"
                ).fetchall()
            for row in rows:
                markup = InlineKeyboardMarkup([[
                    InlineKeyboardButton("✅ APPROVE", callback_data=f"profile_complete:{row['id']}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"profile_reject:{row['id']}")
                ]])
                sent = False
                for admin_id in ADMIN_IDS:
                    try:
                        await application.bot.send_message(
                            chat_id=admin_id,
                            text=(
                                f"⏰ REMINDER: 7 DAYS REPORT STILL PENDING\n"
                                f"Order ID: #{row['id']}\n"
                                f"Profile code: {row['profile_code']}\n"
                                f"Reward: {money(row['reward_usd'])}\n"
                                f"Submitted: {row['created_at']}\n\n"
                                "Would you like to approve or reject this request?"
                            ),
                            reply_markup=markup
                        )
                        sent = True
                    except Exception:
                        log.exception("Could not send 10-day report reminder to admin %s", admin_id)
                if sent:
                    with db() as con:
                        con.execute(
                            "UPDATE profiles SET admin_reminded_at=CURRENT_TIMESTAMP "
                            "WHERE id=? AND status='pending' AND admin_reminded_at IS NULL",
                            (row["id"],)
                        )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Pending 7-day report reminder check failed")
        await asyncio.sleep(3600)


def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN is missing. Set it in the environment or .env file.")
    async def post_init(application):
        # Restore first so the local SQLite database is ready before updates are accepted.
        try:
            await restore_backup_if_database_missing()
        except Exception:
            log.exception("Optional remote restore failed; continuing with local database.")
        init_db()
        try:
            info = await application.bot.get_webhook_info()
            log.info(
                "Telegram webhook diagnostic: configured=%s pending_updates=%s last_error_date=%s last_error=%s",
                bool(info.url), info.pending_update_count, info.last_error_date, info.last_error_message,
            )
        except Exception:
            log.exception("Could not read Telegram webhook status during startup.")
        # post_init runs before Application.start(); use a loop task and clean it up
        # explicitly in post_shutdown instead of Application.create_task here.
        application.bot_data["_pending_report_reminder_task"] = asyncio.create_task(
            remind_admins_about_old_pending_reports(application),
            name="pending-report-reminders",
        )
        try:
            await backup_database_if_due()
        except Exception:
            log.exception("Initial remote backup failed; continuing without remote backup.")

    async def post_shutdown(application):
        task = application.bot_data.pop("_pending_report_reminder_task", None)
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    app = (
        Application.builder()
        .token(TOKEN)
        .connect_timeout(15)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(10)
        .connection_pool_size(16)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    app.add_handler(TypeHandler(Update, enforce_channel_gate), group=-1)
    app.add_handler(ChatMemberHandler(channel_membership_changed, ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(channel_verify_callback, pattern=r"^channel_verify$"))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("balance", balance_cmd))
    app.add_handler(CommandHandler("setrate", setrate))
    app.add_handler(CommandHandler("setminimum", setminimum))
    app.add_handler(CommandHandler("setwithdrawsetting", setwithdrawsetting))
    app.add_handler(CommandHandler("setrefbonus", setrefbonus))
    app.add_handler(CommandHandler("setrefcommission", setrefcommission))
    app.add_handler(CommandHandler("setnewmailprice", setnewmailprice))
    app.add_handler(CommandHandler("giftcard", giftcard))
    app.add_handler(CommandHandler("credit", credit))
    app.add_handler(CommandHandler("demo_job", demo_job))
    app.add_handler(CommandHandler("my_demo_jobs", my_demo_jobs))
    app.add_handler(CommandHandler("demo_status", demo_status))
    app.add_handler(CommandHandler("approve_profile", approve_profile))
    app.add_handler(CommandHandler("reject_profile", reject_profile))
    app.add_handler(CallbackQueryHandler(wallet_currency_callback, pattern=r"^(wallet:withdraw|wallet_currency:)"))
    app.add_handler(CallbackQueryHandler(bot_update_ack_callback, pattern=r"^bot_update_ack:.+$"))
    app.add_handler(CallbackQueryHandler(demo_profile_callback, pattern=r"^demo_profile_(confirm|cancel)$"))
    app.add_handler(CallbackQueryHandler(sample_profile_callback, pattern=r"^sample_profile_(confirm|cancel)$"))
    app.add_handler(CallbackQueryHandler(facebook_profile_callback, pattern=r"^facebook_profile_(confirm|cancel)$"))
    app.add_handler(CallbackQueryHandler(profile_admin_callback, pattern=r"^profile_(complete|reject):\d+$"))
    app.add_handler(CallbackQueryHandler(oldmail_view_photo_callback, pattern=r"^oldmail_view_photo:\d+$"))
    app.add_handler(CallbackQueryHandler(facebook_demo_review_callback, pattern=r"^facebook_demo:(approve|reject):\d+$"))
    app.add_handler(CallbackQueryHandler(review_action_callback, pattern=r"^review:(profile|submission|withdrawal):(approve|reject):\d+$"))
    app.add_handler(CommandHandler("view_proof", view_proof))
    app.add_handler(CommandHandler("approve_submission", approve_submission))
    app.add_handler(CommandHandler("reject_submission", reject_submission))
    app.add_handler(CommandHandler("approve_task", approve_task))
    app.add_handler(CommandHandler("reject_task", reject_task))
    app.add_handler(CommandHandler("approve_withdraw", approve_withdraw))
    app.add_handler(CommandHandler("reject_withdraw", reject_withdraw))
    app.add_handler(MessageHandler(filters.PHOTO | filters.VIDEO | filters.Document.IMAGE, task_media_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle))
    app.add_handler(TypeHandler(Update, backup_after_update), group=99)

    async def log_update_error(update, context):
        log.exception(
            "Unhandled Telegram update error (update_id=%s)",
            getattr(update, "update_id", "unknown"),
            exc_info=context.error,
        )

    app.add_error_handler(log_update_error)
    # Python 3.14 no longer implicitly creates a current event loop in the main thread.
    # python-telegram-bot run_webhook/run_polling expects one to exist.
    asyncio.set_event_loop(asyncio.new_event_loop())
    public_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if public_url:
        # A one-way hash avoids putting the Telegram bot token in the webhook URL.
        webhook_secret = hashlib.sha256(TOKEN.encode("utf-8")).hexdigest()
        log.info("SM GMAIL FARMER BOT webhook mode starting")
        app.run_webhook(
            listen="0.0.0.0",
            port=int(os.getenv("PORT", "10000")),
            url_path=webhook_secret,
            webhook_url=f"{public_url}/{webhook_secret}",
            secret_token=webhook_secret[:64],
            allowed_updates=Update.ALL_TYPES,
        )
    else:
        log.info("SM GMAIL FARMER BOT polling mode starting")
        app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
