import asyncio
import calendar
import hashlib
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import secrets
import sqlite3
import string
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
DB_PATH = os.getenv("DATABASE_PATH", "data.sqlite3")
XGODO_API_KEY = os.getenv("XGODO_API_KEY", "").strip()
XGODO_API_BASE = os.getenv("XGODO_API_BASE", "https://xgodo.com/api/v2").rstrip("/")
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
JOIN_CHANNEL = "@sm_team_bd"
JOIN_CHANNEL_URL = "https://t.me/sm_team_bd"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("sm-gmail-farmer")

LANGUAGES = {"en": "🇬🇧 English", "bn": "🇧🇩 বাংলা", "hi": "🇮🇳 हिन्दी", "ur": "🇵🇰 اردو", "ar": "🇸🇦 العربية"}
LANGUAGE_UI = {
    "en": {"search": "🔎 Search Language", "prompt": "Type a language name (English, Bangla, Hindi, Urdu, or Arabic):", "none": "No matching supported language found. Please try again."},
    "bn": {"search": "🔎 ভাষা খুঁজুন", "prompt": "ভাষার নাম লিখুন (English, Bangla, Hindi, Urdu, Arabic):", "none": "মিল থাকা কোনো সমর্থিত ভাষা পাওয়া যায়নি। আবার চেষ্টা করুন।"},
    "hi": {"search": "🔎 भाषा खोजें", "prompt": "भाषा का नाम लिखें (English, Bangla, Hindi, Urdu, Arabic):", "none": "कोई मिलती-जुलती समर्थित भाषा नहीं मिली। फिर प्रयास करें।"},
    "ur": {"search": "🔎 زبان تلاش کریں", "prompt": "زبان کا نام لکھیں (English, Bangla, Hindi, Urdu, Arabic):", "none": "کوئی مماثل معاون زبان نہیں ملی۔ دوبارہ کوشش کریں۔"},
    "ar": {"search": "🔎 ابحث عن اللغة", "prompt": "اكتب اسم اللغة (English, Bangla, Hindi, Urdu, Arabic):", "none": "لم يتم العثور على لغة مدعومة مطابقة. حاول مرة أخرى."},
}
CURRENCY_BY_LANG = {
    # Currency display is an estimate only; account balances remain denominated in USDT.
    "en": ("GBP", "£", 0.7684),
    "bn": ("BDT", "৳", 124.61),
    "hi": ("INR", "₹", 92.99),
    "ur": ("PKR", "₨", 276.3),
    "ar": ("SAR", "ر.س", 3.75),
}

TRANSLATIONS = {
    "main_menu": {"en":"🏠 Main Menu","bn":"🏠 মূল মেনু","hi":"🏠 मुख्य मेनू","ur":"🏠 مرکزی مینو","ar":"🏠 القائمة الرئيسية"},
    "create_mail": {"en":"📧 CREATE MAIL","bn":"📧 CREATE MAIL","hi":"📧 CREATE MAIL","ur":"📧 CREATE MAIL","ar":"📧 CREATE MAIL"},
    "add_tasks": {"en":"📝 ADD TASKS","bn":"📝 কাজ যোগ করুন","hi":"📝 कार्य जोड़ें","ur":"📝 کام شامل کریں","ar":"📝 إضافة مهام"},
    "user_panel": {"en":"👤 USER PANEL","bn":"👤 ইউজার প্যানেল","hi":"👤 यूज़र पैनल","ur":"👤 صارف پینل","ar":"👤 لوحة المستخدم"},
    "wallet": {"en":"💰 WALLET","bn":"💰 ওয়ালেট","hi":"💰 वॉलेट","ur":"💰 والٹ","ar":"💰 المحفظة"},
    "gift_card": {"en":"🎁 GIFT CARD","bn":"🎁 গিফট কার্ড","hi":"🎁 गिफ्ट कार्ड","ur":"🎁 گفٹ کارڈ","ar":"🎁 بطاقة هدية"},
    "withdraw": {"en":"💸 WITHDRAW","bn":"💸 উত্তোলন","hi":"💸 निकासी","ur":"💸 رقم نکلوائیں","ar":"💸 سحب"},
    "admin_panel": {"en":"🛡️ ADMIN PANEL","bn":"🛡️ অ্যাডমিন প্যানেল","hi":"🛡️ एडमिन पैनल","ur":"🛡️ ایڈمن پینل","ar":"🛡️ لوحة المسؤول"},
    "admin_edit_messages": {"en":"📝 ALL MESSAGE EDIT","bn":"📝 সব মেসেজ এডিট","hi":"📝 सभी संदेश संपादित करें","ur":"📝 تمام پیغامات میں ترمیم","ar":"📝 تعديل جميع الرسائل"},
    "language_button": {"en":"🌐 LANGUAGE","bn":"🌐 ভাষা","hi":"🌐 भाषा","ur":"🌐 زبان","ar":"🌐 اللغة"},
    "old_mail": {"en":"📨 OLD MAIL","bn":"📨 পুরোনো মেইল","hi":"📨 पुराना मेल","ur":"📨 پرانی میل","ar":"📨 بريد قديم"},
    "new_mail": {"en":"✨ NEW MAIL","bn":"✨ নতুন মেইল","hi":"✨ नया मेल","ur":"✨ نئی میل","ar":"✨ بريد جديد"},
    "back": {"en":"⬅️ BACK","bn":"⬅️ ফিরে যান","hi":"⬅️ वापस","ur":"⬅️ واپس","ar":"⬅️ رجوع"},
    "admin_pending_profiles": {"en":"📂 PENDING PROFILES","bn":"📂 অপেক্ষমাণ প্রোফাইল","hi":"📂 लंबित प्रोफ़ाइल","ur":"📂 زیرِ التوا پروفائلز","ar":"📂 الملفات المعلقة"},
    "admin_pending_tasks": {"en":"📝 PENDING TASKS","bn":"📝 অপেক্ষমাণ কাজ","hi":"📝 लंबित कार्य","ur":"📝 زیرِ التوا کام","ar":"📝 المهام المعلقة"},
    "admin_withdrawals": {"en":"💸 WITHDRAWALS","bn":"💸 উত্তোলনের অনুরোধ","hi":"💸 निकासी अनुरोध","ur":"💸 رقم نکلوانے کی درخواستیں","ar":"💸 طلبات السحب"},
    "admin_members": {"en":"👥 MEMBERS","bn":"👥 সদস্য","hi":"👥 सदस्य","ur":"👥 اراکین","ar":"👥 الأعضاء"},
    "admin_make_gift": {"en":"🎁 MAKE GIFT CODE","bn":"🎁 গিফট কোড তৈরি","hi":"🎁 गिफ्ट कोड बनाएं","ur":"🎁 گفٹ کوڈ بنائیں","ar":"🎁 إنشاء رمز هدية"},
    "admin_referral_reward": {"en":"👥 REFERRAL REWARD","bn":"👥 রেফারেল কমিশন","hi":"👥 रेफ़रल इनाम","ur":"👥 ریفرل انعام","ar":"👥 مكافأة الإحالة"},
    "admin_debit": {"en":"➖ DEDUCT MEMBER BALANCE","bn":"➖ মেম্বারের ব্যালেন্স কাটুন","hi":"➖ सदस्य का बैलेंस काटें","ur":"➖ ممبر کا بیلنس کاٹیں","ar":"➖ خصم رصيد العضو"},
    "debit_user_prompt": {"en":"Send the member's Telegram User ID:","bn":"মেম্বারের Telegram User ID পাঠান:","hi":"सदस्य का Telegram User ID भेजें:","ur":"ممبر کا Telegram User ID بھیجیں:","ar":"أرسل معرّف تيليجرام للعضو:"},
    "debit_amount_prompt": {"en":"Enter the amount to deduct in USDT:","bn":"কত USDT কাটবেন লিখুন:","hi":"कितने USDT काटने हैं लिखें:","ur":"کتنے USDT کاٹنے ہیں لکھیں:","ar":"أدخل مبلغ USDT المراد خصمه:"},
    "debit_reason_prompt": {"en":"Enter the reason for this deduction:","bn":"টাকা কাটার কারণ লিখুন:","hi":"कटौती का कारण लिखें:","ur":"کٹوتی کی وجہ لکھیں:","ar":"أدخل سبب الخصم:"},
    "debit_done": {"en":"Deducted {amount} from user {uid}. New balance: {balance}.","bn":"ইউজার {uid}-এর ব্যালেন্স থেকে {amount} কাটা হয়েছে। নতুন ব্যালেন্স: {balance}।","hi":"यूज़र {uid} के बैलेंस से {amount} काटे गए। नया बैलेंस: {balance}।","ur":"صارف {uid} کے بیلنس سے {amount} کاٹ دیے گئے۔ نیا بیلنس: {balance}۔","ar":"تم خصم {amount} من رصيد المستخدم {uid}. الرصيد الجديد: {balance}."},
    "debit_notice": {"en":"⚠️ An admin deducted {amount} from your wallet. Reason: {reason}. New balance: {balance}.","bn":"⚠️ অ্যাডমিন আপনার ওয়ালেট থেকে {amount} কেটেছেন। কারণ: {reason}। নতুন ব্যালেন্স: {balance}।","hi":"⚠️ एडमिन ने आपके वॉलेट से {amount} काटे। कारण: {reason}। नया बैलेंस: {balance}।","ur":"⚠️ ایڈمن نے آپ کے والٹ سے {amount} کاٹ لیے۔ وجہ: {reason}۔ نیا بیلنس: {balance}۔","ar":"⚠️ خصم المسؤول {amount} من محفظتك. السبب: {reason}. الرصيد الجديد: {balance}."},
    "debit_invalid_user": {"en":"User ID is invalid or member was not found. Try again:","bn":"ইউজার আইডি ভুল অথবা মেম্বার পাওয়া যায়নি। আবার দিন:","hi":"यूज़र ID गलत है या सदस्य नहीं मिला। फिर से भेजें:","ur":"یوزر آئی ڈی غلط ہے یا ممبر نہیں ملا۔ دوبارہ بھیجیں:","ar":"معرّف المستخدم غير صحيح أو العضو غير موجود. حاول مجددًا:"},
    "debit_invalid_amount": {"en":"Enter a valid amount greater than zero:","bn":"শূন্যের বেশি সঠিক পরিমাণ লিখুন:","hi":"शून्य से अधिक सही राशि लिखें:","ur":"صفر سے زیادہ درست رقم لکھیں:","ar":"أدخل مبلغًا صحيحًا أكبر من صفر:"},
    "debit_insufficient": {"en":"The member's balance is only {balance}; you cannot deduct more than that.","bn":"মেম্বারের ব্যালেন্স মাত্র {balance}; এর বেশি কাটা যাবে না।","hi":"सदस्य का बैलेंस केवल {balance} है; इससे अधिक नहीं काट सकते।","ur":"ممبر کا بیلنس صرف {balance} ہے؛ اس سے زیادہ نہیں کاٹ سکتے۔","ar":"رصيد العضو {balance} فقط؛ لا يمكنك خصم مبلغ أكبر."},
    "debit_reason_empty": {"en":"Please enter a reason for the deduction:","bn":"টাকা কাটার কারণ লিখুন:","hi":"कटौती का कारण लिखें:","ur":"کٹوتی کی وجہ درج کریں:","ar":"يرجى إدخال سبب الخصم:"},
    "debit_user_missing": {"en":"Member not found.","bn":"মেম্বার পাওয়া যায়নি।","hi":"सदस्य नहीं मिला।","ur":"ممبر نہیں ملا۔","ar":"لم يتم العثور على العضو."},

    "referral": {"en":"👥 REFER & EARN","bn":"👥 রেফার করুন ও আয় করুন","hi":"👥 रेफ़र करें और कमाएँ","ur":"👥 ریفر کریں اور کمائیں","ar":"👥 ادعُ واكسب"},
    "bangladesh": {"en":"🏦 LOCAL PAYMENT","bn":"🏦 স্থানীয় পেমেন্ট","hi":"🏦 स्थानीय भुगतान","ur":"🏦 مقامی ادائیگی","ar":"🏦 دفع محلي"},
    "wallet_title": {"en":"💰 Wallet","bn":"💰 ওয়ালেট","hi":"💰 वॉलेट","ur":"💰 والٹ","ar":"💰 المحفظة"},
    "balance_label": {"en":"USDT Balance","bn":"USDT ব্যালেন্স","hi":"USDT बैलेंस","ur":"USDT بیلنس","ar":"رصيد USDT"},
    "local_balance": {"en":"Approx. {currency} balance","bn":"আনুমানিক {currency} ব্যালেন্স","hi":"लगभग {currency} बैलेंस","ur":"تقریباً {currency} بیلنس","ar":"رصيد تقريبي بـ {currency}"},
    "exchange_note": {"en":"Estimated conversion only; your actual wallet balance remains in USDT.","bn":"এটি আনুমানিক রূপান্তর; আপনার প্রকৃত ওয়ালেট ব্যালেন্স USDT-তেই থাকবে।","hi":"यह केवल अनुमानित रूपांतरण है; आपका वास्तविक वॉलेट बैलेंस USDT में ही रहेगा।","ur":"یہ صرف تخمینی تبدیلی ہے؛ آپ کا اصل والٹ بیلنس USDT میں ہی رہے گا۔","ar":"هذا تحويل تقديري فقط؛ سيظل رصيد محفظتك الفعلي بعملة USDT."},
    "user_panel_title": {"en":"👤 User Panel","bn":"👤 ইউজার প্যানেল","hi":"👤 यूज़र पैनल","ur":"👤 صارف پینل","ar":"👤 لوحة المستخدم"},
    "user_id": {"en":"User ID","bn":"ইউজার আইডি","hi":"यूज़र आईडी","ur":"صارف آئی ڈی","ar":"معرّف المستخدم"},
    "profile_requests": {"en":"Profile requests","bn":"প্রোফাইলের অনুরোধ","hi":"प्रोफ़ाइल अनुरोध","ur":"پروفائل درخواستیں","ar":"طلبات الملفات"},
    "task_requests": {"en":"Task requests","bn":"কাজের অনুরোধ","hi":"कार्य अनुरोध","ur":"کام کی درخواستیں","ar":"طلبات المهام"},
    "usage_setrate":{"en":"Usage: /setrate 120","bn":"ব্যবহার: /setrate 120","hi":"उपयोग: /setrate 120","ur":"استعمال: /setrate 120","ar":"الاستخدام: /setrate 120"},
    "rate_updated":{"en":"Exchange rate updated: 1 USD = {symbol}{rate}","bn":"বিনিময় হার আপডেট হয়েছে: ১ USD = {symbol}{rate}","hi":"विनिमय दर अपडेट हुई: 1 USD = {symbol}{rate}","ur":"شرحِ تبادلہ اپ ڈیٹ ہو گیا: 1 USD = {symbol}{rate}","ar":"تم تحديث سعر الصرف: 1 USD = {symbol}{rate}"},
    "usage_setminimum":{"en":"Usage: /setminimum 1","bn":"ব্যবহার: /setminimum 1","hi":"उपयोग: /setminimum 1","ur":"استعمال: /setminimum 1","ar":"الاستخدام: /setminimum 1"},
    "minimum_updated":{"en":"Minimum withdrawal set to {amount}","bn":"সর্বনিম্ন উত্তোলন নির্ধারণ করা হয়েছে {amount}","hi":"न्यूनतम निकासी {amount} तय की गई","ur":"کم از کم رقم {amount} مقرر کر دی گئی","ar":"تم تحديد الحد الأدنى للسحب عند {amount}"},
    "usage_giftcard":{"en":"Usage: /giftcard 5","bn":"ব্যবহার: /giftcard 5","hi":"उपयोग: /giftcard 5","ur":"استعمال: /giftcard 5","ar":"الاستخدام: /giftcard 5"},
    "giftcard_created":{"en":"Gift card created: {code}\nValue: {amount}","bn":"গিফট কার্ড তৈরি হয়েছে: {code}\nমূল্য: {amount}","hi":"गिफ्ट कार्ड बनाया गया: {code}\nमूल्य: {amount}","ur":"گفٹ کارڈ بن گیا: {code}\nقیمت: {amount}","ar":"تم إنشاء بطاقة الهدية: {code}\nالقيمة: {amount}"},
    "usage_credit":{"en":"Usage: /credit USER_ID 2.50","bn":"ব্যবহার: /credit USER_ID 2.50","hi":"उपयोग: /credit USER_ID 2.50","ur":"استعمال: /credit USER_ID 2.50","ar":"الاستخدام: /credit USER_ID 2.50"},
    "user_not_found":{"en":"User not found.","bn":"ইউজার পাওয়া যায়নি।","hi":"यूज़र नहीं मिला।","ur":"صارف نہیں ملا۔","ar":"لم يتم العثور على المستخدم."},
    "credited":{"en":"Credited {amount} to user {uid}.","bn":"ইউজার {uid}-এর ব্যালেন্সে {amount} যোগ হয়েছে।","hi":"यूज़र {uid} के बैलेंस में {amount} जोड़ा गया।","ur":"صارف {uid} کے بیلنس میں {amount} شامل کر دیا گیا۔","ar":"تمت إضافة {amount} إلى رصيد المستخدم {uid}."},
    "usage_approve_profile":{"en":"Usage: /approve_profile ID","bn":"ব্যবহার: /approve_profile ID","hi":"उपयोग: /approve_profile ID","ur":"استعمال: /approve_profile ID","ar":"الاستخدام: /approve_profile ID"},
    "usage_reject_profile":{"en":"Usage: /reject_profile ID","bn":"ব্যবহার: /reject_profile ID","hi":"उपयोग: /reject_profile ID","ur":"استعمال: /reject_profile ID","ar":"الاستخدام: /reject_profile ID"},
    "profile_approved_admin":{"en":"Profile approved.","bn":"প্রোফাইল অনুমোদন করা হয়েছে।","hi":"प्रोफ़ाइल स्वीकृत।","ur":"پروفائل منظور ہو گیا۔","ar":"تمت الموافقة على الملف."},
    "profile_rejected_admin":{"en":"Profile rejected.","bn":"প্রোফাইল বাতিল করা হয়েছে।","hi":"प्रोफ़ाइल अस्वीकार।","ur":"پروفائل مسترد ہو گیا۔","ar":"تم رفض الملف."},
    "pending_profile_missing":{"en":"Pending profile not found.","bn":"অপেক্ষমাণ প্রোফাইল পাওয়া যায়নি।","hi":"लंबित प्रोफ़ाइल नहीं मिली।","ur":"زیرِ التوا پروفائل نہیں ملا۔","ar":"لم يتم العثور على ملف معلق."},
    "usage_approve_task":{"en":"Usage: /approve_task ID REWARD_USD","bn":"ব্যবহার: /approve_task ID REWARD_USD","hi":"उपयोग: /approve_task ID REWARD_USD","ur":"استعمال: /approve_task ID REWARD_USD","ar":"الاستخدام: /approve_task ID REWARD_USD"},
    "pending_task_missing":{"en":"Pending task not found.","bn":"অপেক্ষমাণ কাজ পাওয়া যায়নি।","hi":"लंबित कार्य नहीं मिला।","ur":"زیرِ التوا کام نہیں ملا۔","ar":"لم يتم العثور على مهمة معلقة."},
    "task_already_reviewed":{"en":"This task has already been reviewed.","bn":"এই কাজটি ইতিমধ্যে পর্যালোচনা করা হয়েছে।","hi":"इस कार्य की समीक्षा पहले ही हो चुकी है।","ur":"اس کام کا پہلے ہی جائزہ لیا جا چکا ہے۔","ar":"تمت مراجعة هذه المهمة بالفعل."},
    "task_approved_admin":{"en":"Task approved and {amount} credited.","bn":"কাজ অনুমোদিত হয়েছে এবং {amount} যোগ করা হয়েছে।","hi":"कार्य स्वीकृत हुआ और {amount} जमा किया गया।","ur":"کام منظور ہو گیا اور {amount} جمع کر دیا گیا۔","ar":"تمت الموافقة على المهمة وإضافة {amount}."},
    "task_rejected_admin":{"en":"Task rejected.","bn":"কাজ বাতিল করা হয়েছে।","hi":"कार्य अस्वीकार किया गया।","ur":"کام مسترد کر دیا گیا۔","ar":"تم رفض المهمة."},
    "usage_reject_task":{"en":"Usage: /reject_task ID","bn":"ব্যবহার: /reject_task ID","hi":"उपयोग: /reject_task ID","ur":"استعمال: /reject_task ID","ar":"الاستخدام: /reject_task ID"},
    "usage_approve_withdraw":{"en":"Usage: /approve_withdraw ID","bn":"ব্যবহার: /approve_withdraw ID","hi":"उपयोग: /approve_withdraw ID","ur":"استعمال: /approve_withdraw ID","ar":"الاستخدام: /approve_withdraw ID"},
    "usage_reject_withdraw":{"en":"Usage: /reject_withdraw ID","bn":"ব্যবহার: /reject_withdraw ID","hi":"उपयोग: /reject_withdraw ID","ur":"استعمال: /reject_withdraw ID","ar":"الاستخدام: /reject_withdraw ID"},
    "withdraw_approved_admin":{"en":"Withdrawal marked approved. Process payment manually.","bn":"উত্তোলন অনুমোদিত হয়েছে। পেমেন্ট ম্যানুয়ালি পাঠাতে হবে।","hi":"निकासी स्वीकृत हुई। भुगतान मैन्युअल रूप से करें।","ur":"رقم نکلوانے کی درخواست منظور ہوئی۔ ادائیگی دستی طور پر کریں۔","ar":"تمت الموافقة على السحب. يجب تنفيذ الدفع يدويًا."},
    "withdraw_rejected_admin":{"en":"Withdrawal rejected and balance refunded.","bn":"উত্তোলন বাতিল হয়েছে এবং ব্যালেন্স ফেরত দেওয়া হয়েছে।","hi":"निकासी अस्वीकार हुई और बैलेंस वापस कर दिया गया।","ur":"درخواست مسترد ہوئی اور رقم واپس کر دی گئی۔","ar":"تم رفض السحب وإعادة الرصيد."},
    "pending_withdraw_missing":{"en":"Pending withdrawal not found.","bn":"অপেক্ষমাণ উত্তোলনের অনুরোধ পাওয়া যায়নি।","hi":"लंबित निकासी अनुरोध नहीं मिला।","ur":"زیرِ التوا درخواست نہیں ملی۔","ar":"لم يتم العثور على طلب سحب معلق."},
    "withdraw_already_reviewed":{"en":"This withdrawal has already been reviewed.","bn":"এই উত্তোলনের অনুরোধটি ইতিমধ্যে পর্যালোচনা করা হয়েছে।","hi":"इस निकासी की समीक्षा पहले ही हो चुकी है।","ur":"اس درخواست کا پہلے ہی جائزہ لیا جا چکا ہے۔","ar":"تمت مراجعة طلب السحب هذا بالفعل."},    "admin_profile_row":{"en":"#{id} | User {uid}\\n{code} | {kind}\\nName: {name} | DOB: {dob}\\nApprove: /approve_profile {id} | Reject: /reject_profile {id}","bn":"#{id} | ইউজার {uid}\\n{code} | {kind}\\nনাম: {name} | জন্মতারিখ: {dob}\\nঅনুমোদন: /approve_profile {id} | বাতিল: /reject_profile {id}","hi":"#{id} | यूज़र {uid}\\n{code} | {kind}\\nनाम: {name} | जन्मतिथि: {dob}\\nस्वीकृत: /approve_profile {id} | अस्वीकार: /reject_profile {id}","ur":"#{id} | صارف {uid}\\n{code} | {kind}\\nنام: {name} | تاریخ پیدائش: {dob}\\nمنظور: /approve_profile {id} | مسترد: /reject_profile {id}","ar":"#{id} | المستخدم {uid}\\n{code} | {kind}\\nالاسم: {name} | تاريخ الميلاد: {dob}\\nموافقة: /approve_profile {id} | رفض: /reject_profile {id}"},
    "admin_task_row":{"en":"#{id} | User {uid}\\n{details}\\nApprove: /approve_task {id} REWARD_USD | Reject: /reject_task {id}","bn":"#{id} | ইউজার {uid}\\n{details}\\nঅনুমোদন: /approve_task {id} REWARD_USD | বাতিল: /reject_task {id}","hi":"#{id} | यूज़र {uid}\\n{details}\\nस्वीकृत: /approve_task {id} REWARD_USD | अस्वीकार: /reject_task {id}","ur":"#{id} | صارف {uid}\\n{details}\\nمنظور: /approve_task {id} REWARD_USD | مسترد: /reject_task {id}","ar":"#{id} | المستخدم {uid}\\n{details}\\nموافقة: /approve_task {id} REWARD_USD | رفض: /reject_task {id}"},
    "admin_withdraw_row":{"en":"#{id} | User {uid} | {amount}\\nMethod: {method} — {destination}\\nApprove: /approve_withdraw {id} | Reject: /reject_withdraw {id}","bn":"#{id} | ইউজার {uid} | {amount}\\nপদ্ধতি: {method} — {destination}\\nঅনুমোদন: /approve_withdraw {id} | বাতিল: /reject_withdraw {id}","hi":"#{id} | यूज़र {uid} | {amount}\\nतरीका: {method} — {destination}\\nस्वीकृत: /approve_withdraw {id} | अस्वीकार: /reject_withdraw {id}","ur":"#{id} | صارف {uid} | {amount}\\nطریقہ: {method} — {destination}\\nمنظور: /approve_withdraw {id} | مسترد: /reject_withdraw {id}","ar":"#{id} | المستخدم {uid} | {amount}\\nالطريقة: {method} — {destination}\\nموافقة: /approve_withdraw {id} | رفض: /reject_withdraw {id}"},
}

# Every bot-authored user/admin message and every keyboard label is selected from this catalogue.
TEXT = {
"choose_language": {
"en":"🌐 Choose your language:", "bn":"🌐 আপনার ভাষা নির্বাচন করুন:", "hi":"🌐 अपनी भाषा चुनें:", "ur":"🌐 اپنی زبان منتخب کریں:", "ar":"🌐 اختر لغتك:"},
"language_saved": {
"en":"✅ Language changed to {language}.", "bn":"✅ ভাষা পরিবর্তন করে {language} করা হয়েছে।", "hi":"✅ भाषा {language} में बदल दी गई है।", "ur":"✅ زبان {language} میں تبدیل کر دی گئی ہے۔", "ar":"✅ تم تغيير اللغة إلى {language}."},
"welcome": {
"en":"✨ Welcome to SM GMAIL FARMER BOT!\nChoose an option from the menu below.\n\nℹ️ This bot manages fictional virtual profiles only. It does not create or provide real Gmail accounts. Never share passwords, 2FA codes, or recovery details.", 
"bn":"✨ SM GMAIL FARMER BOT-এ স্বাগতম!\nনিচের মেনু থেকে একটি অপশন বেছে নিন।\n\nℹ️ এই বট শুধুমাত্র কাল্পনিক ভার্চুয়াল প্রোফাইল পরিচালনা করে। এটি বাস্তব Gmail অ্যাকাউন্ট তৈরি বা সরবরাহ করে না। কখনো পাসওয়ার্ড, 2FA কোড বা রিকভারি তথ্য শেয়ার করবেন না।",
"hi":"✨ SM GMAIL FARMER BOT में आपका स्वागत है!\nनीचे दिए गए मेनू से विकल्प चुनें।\n\nℹ️ यह बॉट केवल काल्पनिक वर्चुअल प्रोफ़ाइल संभालता है। यह वास्तविक Gmail खाते नहीं बनाता या देता। पासवर्ड, 2FA कोड या रिकवरी जानकारी कभी साझा न करें।",
"ur":"✨ SM GMAIL FARMER BOT میں خوش آمدید!\nنیچے دیے گئے مینو سے ایک آپشن منتخب کریں۔\n\nℹ️ یہ بوٹ صرف فرضی ورچوئل پروفائلز کا انتظام کرتا ہے۔ یہ حقیقی Gmail اکاؤنٹس نہیں بناتا یا فراہم کرتا۔ پاس ورڈ، 2FA کوڈ یا ریکوری معلومات کبھی شیئر نہ کریں۔",
"ar":"✨ مرحبًا بك في SM GMAIL FARMER BOT!\nاختر خيارًا من القائمة أدناه.\n\nℹ️ يدير هذا البوت ملفات تعريف افتراضية خيالية فقط. لا ينشئ حسابات Gmail حقيقية ولا يوفرها. لا تشارك كلمات المرور أو رموز 2FA أو بيانات الاسترداد أبدًا."},
"main_menu":"🏠 Main Menu", "create_mail":"📧 CREATE MAIL", "add_tasks":"📝 ADD TASKS", "user_panel":"👤 USER PANEL", "wallet":"💰 WALLET", "gift_card":"🎁 GIFT CARD", "withdraw":"💸 WITHDRAW", "admin_panel":"🛡️ ADMIN PANEL", "language_button":"🌐 LANGUAGE",
"old_mail":"📨 OLD MAIL", "new_mail":"✨ NEW MAIL", "back":"⬅️ BACK",
"admin_pending_profiles":"📂 PENDING PROFILES", "admin_new_mail":"✨ NEW MAIL", "admin_5h_mail":"🕔 5 HOURS OLD", "admin_1d_mail":"📅 1 DAY OLD", "admin_4d_mail":"📆 4 DAYS OLD", "admin_pending_tasks":"📝 PENDING TASKS", "admin_withdrawals":"💸 WITHDRAWALS", "admin_members":"👥 MEMBERS", "admin_member_balance":"💳 MEMBER BALANCE",
"choose_category":{"en":"Choose a virtual profile category:", "bn":"ভার্চুয়াল প্রোফাইলের ধরন নির্বাচন করুন:", "hi":"वर्चुअल प्रोफ़ाइल का प्रकार चुनें:", "ur":"ورچوئل پروفائل کی قسم منتخب کریں:", "ar":"اختر فئة الملف الافتراضي:"},
"enter_name":{"en":"✍️ Enter a display name, or type AUTO for a randomly generated fictional name.\n\n⚠️ Do not send passwords, 2FA codes, QR codes, recovery details, or screenshots.", "bn":"✍️ একটি প্রদর্শিত নাম লিখুন, অথবা এলোমেলো কাল্পনিক নামের জন্য AUTO লিখুন।\n\n⚠️ পাসওয়ার্ড, 2FA কোড, QR কোড, রিকভারি তথ্য বা স্ক্রিনশট পাঠাবেন না।", "hi":"✍️ डिस्प्ले नाम लिखें या यादृच्छिक काल्पनिक नाम के लिए AUTO लिखें।\n\n⚠️ पासवर्ड, 2FA कोड, QR कोड, रिकवरी जानकारी या स्क्रीनशॉट न भेजें।", "ur":"✍️ ڈسپلے نام درج کریں یا بے ترتیب فرضی نام کے لیے AUTO لکھیں۔\n\n⚠️ پاس ورڈ، 2FA کوڈ، QR کوڈ، ریکوری معلومات یا اسکرین شاٹس نہ بھیجیں۔", "ar":"✍️ أدخل اسمًا للعرض، أو اكتب AUTO لإنشاء اسم خيالي عشوائي.\n\n⚠️ لا ترسل كلمات المرور أو رموز 2FA أو رموز QR أو بيانات الاسترداد أو لقطات الشاشة."},
"new_mail_template":{"en":"✨ Your fictional demo profile\\nName: {AUTO_NAME}\\nDate of birth: {AUTO_DOB}\\nDemo password: {AUTO_PASSWORD}\\n\\nFor demonstration only — not a real Gmail account.",
"bn":"✨ আপনার কাল্পনিক ডেমো প্রোফাইল\\nনাম: {AUTO_NAME}\\nজন্ম তারিখ: {AUTO_DOB}\\nডেমো পাসওয়ার্ড: {AUTO_PASSWORD}\\n\\nশুধুমাত্র ডেমোর জন্য — এটি বাস্তব Gmail অ্যাকাউন্ট নয়।",
"hi":"✨ आपका काल्पनिक डेमो प्रोफ़ाइल\\nनाम: {AUTO_NAME}\\nजन्म तिथि: {AUTO_DOB}\\nडेमो पासवर्ड: {AUTO_PASSWORD}\\n\\nकेवल डेमो के लिए — यह वास्तविक Gmail खाता नहीं है।",
"ur":"✨ آپ کا فرضی ڈیمو پروفائل\\nنام: {AUTO_NAME}\\nتاریخ پیدائش: {AUTO_DOB}\\nڈیمو پاس ورڈ: {AUTO_PASSWORD}\\n\\nصرف ڈیمو کے لیے — یہ حقیقی Gmail اکاؤنٹ نہیں ہے۔",
"ar":"✨ ملفك التجريبي الخيالي\\nالاسم: {AUTO_NAME}\\nتاريخ الميلاد: {AUTO_DOB}\\nكلمة مرور تجريبية: {AUTO_PASSWORD}\\n\\nللعرض التجريبي فقط — ليس حساب Gmail حقيقيًا."},
"profile_submitted":{"en":"✅ Virtual profile submitted for admin review.\nRequest: #{id}\nReference: {code}\nDisplay name: {name}\nFictional birth date: {dob}\nStatus: Pending", "bn":"✅ ভার্চুয়াল প্রোফাইলটি অ্যাডমিন পর্যালোচনার জন্য জমা হয়েছে।\nঅনুরোধ: #{id}\nরেফারেন্স: {code}\nপ্রদর্শিত নাম: {name}\nকাল্পনিক জন্মতারিখ: {dob}\nঅবস্থা: অপেক্ষমাণ", "hi":"✅ वर्चुअल प्रोफ़ाइल एडमिन समीक्षा के लिए भेज दी गई।\nअनुरोध: #{id}\nरेफरेंस: {code}\nडिस्प्ले नाम: {name}\nकाल्पनिक जन्मतिथि: {dob}\nस्थिति: लंबित", "ur":"✅ ورچوئل پروفائل ایڈمن کے جائزے کے لیے جمع ہو گیا۔\nدرخواست: #{id}\nحوالہ: {code}\nڈسپلے نام: {name}\nفرضی تاریخِ پیدائش: {dob}\nحالت: زیرِ التوا", "ar":"✅ تم إرسال الملف الافتراضي لمراجعة المسؤول.\nالطلب: #{id}\nالمرجع: {code}\nاسم العرض: {name}\nتاريخ ميلاد خيالي: {dob}\nالحالة: قيد الانتظار"},
"task_prompt":{"en":"📝 Describe the task in one message. Do not include passwords or authentication codes.", "bn":"📝 এক মেসেজে কাজের বিবরণ লিখুন। পাসওয়ার্ড বা অথেনটিকেশন কোড দেবেন না।", "hi":"📝 एक संदेश में कार्य का विवरण लिखें। पासवर्ड या प्रमाणीकरण कोड शामिल न करें।", "ur":"📝 ایک پیغام میں کام کی تفصیل لکھیں۔ پاس ورڈ یا تصدیقی کوڈ شامل نہ کریں۔", "ar":"📝 صف المهمة في رسالة واحدة. لا تُدرج كلمات مرور أو رموز مصادقة."},
"task_submitted":{"en":"✅ Task submitted. Request #{id}. Status: Pending.", "bn":"✅ কাজ জমা হয়েছে। অনুরোধ #{id}। অবস্থা: অপেক্ষমাণ।", "hi":"✅ कार्य जमा हो गया। अनुरोध #{id}। स्थिति: लंबित।", "ur":"✅ کام جمع ہو گیا۔ درخواست #{id}۔ حالت: زیرِ التوا۔", "ar":"✅ تم إرسال المهمة. الطلب #{id}. الحالة: قيد الانتظار."},
"wallet_title":"💰 Wallet", "balance_label":"Balance", "approx_bdt":"Approx. BDT", "usd_rate":"USD rate",
"user_panel_title":"👤 User Panel", "user_id":"User ID", "profile_requests":"Profile requests", "task_requests":"Task requests",
"send_gift_code":{"en":"🎁 Send your gift card code:", "bn":"🎁 আপনার গিফট কার্ড কোড পাঠান:", "hi":"🎁 अपना गिफ्ट कार्ड कोड भेजें:", "ur":"🎁 اپنا گفٹ کارڈ کوڈ بھیجیں:", "ar":"🎁 أرسل رمز بطاقة الهدية:"},
"invalid_gift":{"en":"❌ Invalid or already redeemed gift card.", "bn":"❌ ভুল অথবা ইতিমধ্যে ব্যবহার করা গিফট কার্ড।", "hi":"❌ अमान्य या पहले से रिडीम किया गया गिफ्ट कार्ड।", "ur":"❌ غلط یا پہلے سے استعمال شدہ گفٹ کارڈ۔", "ar":"❌ بطاقة هدية غير صالحة أو تم استردادها بالفعل."},
"gift_redeemed":{"en":"✅ Gift card redeemed. Added {amount} to your balance.", "bn":"✅ গিফট কার্ড ব্যবহার হয়েছে। আপনার ব্যালেন্সে {amount} যোগ হয়েছে।", "hi":"✅ गिफ्ट कार्ड रिडीम हो गया। आपके बैलेंस में {amount} जोड़ा गया।", "ur":"✅ گفٹ کارڈ استعمال ہو گیا۔ آپ کے بیلنس میں {amount} شامل کر دیا گیا۔", "ar":"✅ تم استرداد بطاقة الهدية. تمت إضافة {amount} إلى رصيدك."},
"choose_method":{"en":"💸 Choose a withdrawal method:", "bn":"💸 টাকা তোলার পদ্ধতি নির্বাচন করুন:", "hi":"💸 निकासी का तरीका चुनें:", "ur":"💸 رقم نکلوانے کا طریقہ منتخب کریں:", "ar":"💸 اختر طريقة السحب:"},
"usdt":"₮ USDT", "bangladesh":"🇧🇩 BANGLADESH",
"choose_method_error":{"en":"Please choose USDT or BANGLADESH.", "bn":"USDT অথবা BANGLADESH নির্বাচন করুন।", "hi":"कृपया USDT या BANGLADESH चुनें।", "ur":"براہ کرم USDT یا BANGLADESH منتخب کریں۔", "ar":"يرجى اختيار USDT أو BANGLADESH."},
"destination_prompt":{"en":"📥 Enter destination details. For USDT include the network and wallet address; for Bangladesh enter the payment method and number.", "bn":"📥 পেমেন্টের তথ্য দিন। USDT হলে নেটওয়ার্ক ও ওয়ালেট ঠিকানা; বাংলাদেশ হলে পেমেন্ট পদ্ধতি ও নম্বর লিখুন।", "hi":"📥 भुगतान विवरण दर्ज करें। USDT के लिए नेटवर्क और वॉलेट पता; Bangladesh के लिए भुगतान तरीका और नंबर लिखें।", "ur":"📥 ادائیگی کی تفصیلات درج کریں۔ USDT کے لیے نیٹ ورک اور والٹ ایڈریس؛ بنگلہ دیش کے لیے ادائیگی کا طریقہ اور نمبر درج کریں۔", "ar":"📥 أدخل تفاصيل الوجهة. لـ USDT أضف الشبكة وعنوان المحفظة؛ وللبنغلاديش أدخل طريقة الدفع والرقم."},
"amount_prompt":{"en":"Enter withdrawal amount in USD (example: 5):", "bn":"কত USD তুলতে চান লিখুন (উদাহরণ: 5):", "hi":"निकासी की राशि USD में लिखें (उदाहरण: 5):", "ur":"رقم نکلوانے کی مقدار USD میں درج کریں (مثال: 5):", "ar":"أدخل مبلغ السحب بالدولار (مثال: 5):"},
"invalid_amount":{"en":"Enter a valid positive amount in USD.", "bn":"সঠিক ধনাত্মক USD পরিমাণ লিখুন।", "hi":"USD में एक मान्य सकारात्मक राशि दर्ज करें।", "ur":"USD میں درست مثبت رقم درج کریں۔", "ar":"أدخل مبلغًا موجبًا وصحيحًا بالدولار."},
"minimum_withdraw":{"en":"Minimum withdrawal is {amount}.", "bn":"সর্বনিম্ন উত্তোলনের পরিমাণ {amount}।", "hi":"न्यूनतम निकासी {amount} है।", "ur":"کم از کم رقم نکلوانے کی حد {amount} ہے۔", "ar":"الحد الأدنى للسحب هو {amount}."},
"insufficient":{"en":"❌ Insufficient balance.", "bn":"❌ পর্যাপ্ত ব্যালেন্স নেই।", "hi":"❌ अपर्याप्त बैलेंस।", "ur":"❌ بیلنس ناکافی ہے۔", "ar":"❌ الرصيد غير كافٍ."},
"withdraw_submitted":{"en":"✅ Withdrawal request #{id} submitted for admin review: {amount}.", "bn":"✅ উত্তোলনের অনুরোধ #{id} অ্যাডমিনের পর্যালোচনার জন্য জমা হয়েছে: {amount}।", "hi":"✅ निकासी अनुरोध #{id} एडमिन समीक्षा के लिए भेजा गया: {amount}।", "ur":"✅ رقم نکلوانے کی درخواست #{id} ایڈمن کے جائزے کے لیے جمع ہو گئی: {amount}۔", "ar":"✅ تم إرسال طلب السحب #{id} لمراجعة المسؤول: {amount}."},
"admin_only":"🛡️ Admin Panel", "access_denied":{"en":"⛔ Access denied.", "bn":"⛔ প্রবেশাধিকার নেই।", "hi":"⛔ प्रवेश अस्वीकृत।", "ur":"⛔ رسائی مسترد۔", "ar":"⛔ تم رفض الوصول."},
"admin_hint":{"en":"Choose a queue or use /help for admin commands.", "bn":"একটি তালিকা নির্বাচন করুন অথবা অ্যাডমিন কমান্ডের জন্য /help ব্যবহার করুন।", "hi":"कोई सूची चुनें या एडमिन कमांड के लिए /help उपयोग करें।", "ur":"فہرست منتخب کریں یا ایڈمن کمانڈز کے لیے /help استعمال کریں۔", "ar":"اختر قائمة أو استخدم /help لأوامر المسؤول."},
"no_pending_profiles":{"en":"No pending profiles.", "bn":"কোনো অপেক্ষমাণ প্রোফাইল নেই।", "hi":"कोई लंबित प्रोफ़ाइल नहीं है।", "ur":"کوئی زیرِ التوا پروفائل نہیں۔", "ar":"لا توجد ملفات تعريف معلقة."},
"no_pending_tasks":{"en":"No pending tasks.", "bn":"কোনো অপেক্ষমাণ কাজ নেই।", "hi":"कोई लंबित कार्य नहीं है।", "ur":"کوئی زیرِ التوا کام نہیں۔", "ar":"لا توجد مهام معلقة."},
"no_pending_withdrawals":{"en":"No pending withdrawals.", "bn":"কোনো অপেক্ষমাণ উত্তোলন নেই।", "hi":"कोई लंबित निकासी नहीं है।", "ur":"کوئی زیرِ التوا رقم نکلوانے کی درخواست نہیں۔", "ar":"لا توجد طلبات سحب معلقة."},
"registered_members":{"en":"Registered members: {count}", "bn":"নিবন্ধিত সদস্য: {count}", "hi":"पंजीकृत सदस्य: {count}", "ur":"رجسٹرڈ اراکین: {count}", "ar":"الأعضاء المسجلون: {count}"},
"menu_fallback":{"en":"Please choose an option from the menu.", "bn":"মেনু থেকে একটি অপশন নির্বাচন করুন।", "hi":"कृपया मेनू से विकल्प चुनें।", "ur":"براہ کرم مینو سے آپشن منتخب کریں۔", "ar":"يرجى اختيار خيار من القائمة."},
"help_text":{"en":"User commands: /start, /balance, /language\nAdmin commands: /setrate amount, /setminimum amount, /giftcard amount, /credit user_id amount, /approve_profile id, /reject_profile id, /approve_task id reward, /reject_task id, /approve_withdraw id, /reject_withdraw id", "bn":"ইউজার কমান্ড: /start, /balance, /language\nঅ্যাডমিন কমান্ড: /setrate amount, /setminimum amount, /giftcard amount, /credit user_id amount, /approve_profile id, /reject_profile id, /approve_task id reward, /reject_task id, /approve_withdraw id, /reject_withdraw id", "hi":"यूज़र कमांड: /start, /balance, /language\nएडमिन कमांड: /setrate amount, /setminimum amount, /giftcard amount, /credit user_id amount, /approve_profile id, /reject_profile id, /approve_task id reward, /reject_task id, /approve_withdraw id, /reject_withdraw id", "ur":"صارف کمانڈز: /start, /balance, /language\nایڈمن کمانڈز: /setrate amount, /setminimum amount, /giftcard amount, /credit user_id amount, /approve_profile id, /reject_profile id, /approve_task id reward, /reject_task id, /approve_withdraw id, /reject_withdraw id", "ar":"أوامر المستخدم: /start, /balance, /language\nأوامر المسؤول: /setrate amount, /setminimum amount, /giftcard amount, /credit user_id amount, /approve_profile id, /reject_profile id, /approve_task id reward, /reject_task id, /approve_withdraw id, /reject_withdraw id"},
"approved_profile":{"en":"✅ Your virtual profile request #{id} has been approved.", "bn":"✅ আপনার ভার্চুয়াল প্রোফাইলের অনুরোধ #{id} অনুমোদিত হয়েছে।", "hi":"✅ आपका वर्चुअल प्रोफ़ाइल अनुरोध #{id} स्वीकृत हो गया है।", "ur":"✅ آپ کی ورچوئل پروفائل درخواست #{id} منظور ہو گئی ہے۔", "ar":"✅ تمت الموافقة على طلب ملفك الافتراضي #{id}."},
"rejected_profile":{"en":"❌ Your virtual profile request #{id} was rejected.", "bn":"❌ আপনার ভার্চুয়াল প্রোফাইলের অনুরোধ #{id} مسترد হয়েছে।", "hi":"❌ आपका वर्चुअल प्रोफ़ाइल अनुरोध #{id} अस्वीकार कर दिया गया।", "ur":"❌ آپ کی ورچوئل پروفائل درخواست #{id} مسترد ہو گئی۔", "ar":"❌ تم رفض طلب ملفك الافتراضي #{id}."},
"approved_task":{"en":"✅ Your task #{id} was approved. {amount} has been added to your wallet.", "bn":"✅ আপনার কাজ #{id} অনুমোদিত হয়েছে। আপনার ওয়ালেটে {amount} যোগ হয়েছে।", "hi":"✅ आपका कार्य #{id} स्वीकृत हो गया। {amount} आपके वॉलेट में जोड़ दिया गया।", "ur":"✅ آپ کا کام #{id} منظور ہو گیا۔ {amount} آپ کے والٹ میں شامل کر دیا گیا۔", "ar":"✅ تمت الموافقة على مهمتك #{id}. تمت إضافة {amount} إلى محفظتك."},
"rejected_task":{"en":"❌ Your task request #{id} was rejected.", "bn":"❌ আপনার কাজের অনুরোধ #{id} বাতিল হয়েছে।", "hi":"❌ आपका कार्य अनुरोध #{id} अस्वीकार कर दिया गया।", "ur":"❌ آپ کی کام کی درخواست #{id} مسترد ہو گئی۔", "ar":"❌ تم رفض طلب مهمتك #{id}."},
"approved_withdraw":{"en":"✅ Your withdrawal #{id} ({amount}) was approved for processing. Payment is not confirmed until sent.", "bn":"✅ আপনার উত্তোলন #{id} ({amount}) প্রক্রিয়াকরণের জন্য অনুমোদিত হয়েছে। টাকা পাঠানো না হওয়া পর্যন্ত পেমেন্ট নিশ্চিত নয়।", "hi":"✅ आपकी निकासी #{id} ({amount}) प्रोसेसिंग के लिए स्वीकृत हुई। भेजे जाने तक भुगतान की पुष्टि नहीं है।", "ur":"✅ آپ کی رقم نکلوانے کی درخواست #{id} ({amount}) پراسیسنگ کے لیے منظور ہوئی۔ بھیجنے تک ادائیگی کی تصدیق نہیں۔", "ar":"✅ تمت الموافقة على سحبك #{id} ({amount}) للمعالجة. لا يتأكد الدفع حتى إرساله."},
"admin_new_profile":{"en":"🆕 New virtual profile #{id} | User: {uid}\nType: {kind}\nName: {name}\nFictional DOB: {dob}\nApprove: /approve_profile {id} | Reject: /reject_profile {id}", "bn":"🆕 নতুন ভার্চুয়াল প্রোফাইল #{id} | ইউজার: {uid}\nধরন: {kind}\nনাম: {name}\nকাল্পনিক জন্মতারিখ: {dob}\nঅনুমোদন: /approve_profile {id} | বাতিল: /reject_profile {id}", "hi":"🆕 नई वर्चुअल प्रोफ़ाइल #{id} | यूज़र: {uid}\nप्रकार: {kind}\nनाम: {name}\nकाल्पनिक जन्मतिथि: {dob}\nस्वीकृत: /approve_profile {id} | अस्वीकार: /reject_profile {id}", "ur":"🆕 نیا ورچوئل پروفائل #{id} | صارف: {uid}\nقسم: {kind}\nنام: {name}\nفرضی تاریخ پیدائش: {dob}\nمنظور: /approve_profile {id} | مسترد: /reject_profile {id}", "ar":"🆕 ملف افتراضي جديد #{id} | المستخدم: {uid}\nالنوع: {kind}\nالاسم: {name}\nتاريخ ميلاد خيالي: {dob}\nموافقة: /approve_profile {id} | رفض: /reject_profile {id}"},
"admin_new_task":{"en":"🆕 New task request #{id} | User: {uid}\n{details}\nApprove: /approve_task {id} REWARD_USD | Reject: /reject_task {id}", "bn":"🆕 নতুন কাজের অনুরোধ #{id} | ইউজার: {uid}\n{details}\nঅনুমোদন: /approve_task {id} REWARD_USD | বাতিল: /reject_task {id}", "hi":"🆕 नया कार्य अनुरोध #{id} | यूज़र: {uid}\n{details}\nस्वीकृत: /approve_task {id} REWARD_USD | अस्वीकार: /reject_task {id}", "ur":"🆕 کام کی نئی درخواست #{id} | صارف: {uid}\n{details}\nمنظور: /approve_task {id} REWARD_USD | مسترد: /reject_task {id}", "ar":"🆕 طلب مهمة جديدة #{id} | المستخدم: {uid}\n{details}\nموافقة: /approve_task {id} REWARD_USD | رفض: /reject_task {id}"},
"admin_new_withdraw":{"en":"🆕 Withdrawal #{id} | User: {uid} | Amount: {amount}\nMethod: {method}\nDestination: {destination}\nApprove: /approve_withdraw {id} | Reject: /reject_withdraw {id}", "bn":"🆕 উত্তোলন #{id} | ইউজার: {uid} | পরিমাণ: {amount}\nপদ্ধতি: {method}\nগন্তব্য: {destination}\nঅনুমোদন: /approve_withdraw {id} | বাতিল: /reject_withdraw {id}", "hi":"🆕 निकासी #{id} | यूज़र: {uid} | राशि: {amount}\nतरीका: {method}\nगंतव्य: {destination}\nस्वीकृत: /approve_withdraw {id} | अस्वीकार: /reject_withdraw {id}", "ur":"🆕 رقم نکلوانا #{id} | صارف: {uid} | رقم: {amount}\nطریقہ: {method}\nمنزل: {destination}\nمنظور: /approve_withdraw {id} | مسترد: /reject_withdraw {id}", "ar":"🆕 سحب #{id} | المستخدم: {uid} | المبلغ: {amount}\nالطريقة: {method}\nالوجهة: {destination}\nموافقة: /approve_withdraw {id} | رفض: /reject_withdraw {id}"},
"gift_code_prompt": {"en":"Enter the exact gift code you want to create:","bn":"আপনি যে গিফট কোডটি তৈরি করতে চান সেটি লিখুন:","hi":"बनाने के लिए सटीक गिफ्ट कोड लिखें:","ur":"جو گفٹ کوڈ بنانا ہے وہ درج کریں:","ar":"أدخل رمز الهدية الذي تريد إنشاءه:"},
"gift_amount_prompt": {"en":"Enter the credit amount in USD:","bn":"কত USD ক্রেডিট হবে লিখুন:","hi":"क्रेडिट राशि USD में लिखें:","ur":"کریڈٹ کی رقم USD میں درج کریں:","ar":"أدخل مبلغ الرصيد بالدولار:"},
"gift_limit_prompt": {"en":"Enter the maximum number of users who can redeem this code:","bn":"সর্বোচ্চ কতজন এই কোড ব্যবহার করতে পারবে লিখুন:","hi":"इस कोड को रिडीम करने वाले अधिकतम उपयोगकर्ताओं की संख्या लिखें:","ur":"اس کوڈ کو استعمال کرنے والے زیادہ سے زیادہ صارفین کی تعداد درج کریں:","ar":"أدخل الحد الأقصى لعدد المستخدمين الذين يمكنهم استرداد الرمز:"},
"gift_created_admin": {"en":"✅ Gift code created privately.\nCode: {code}\nCredit: ${amount}\nMaximum redemptions: {limit}","bn":"✅ গিফট কোড তৈরি হয়েছে।\nকোড: {code}\nক্রেডিট: ${amount}\nসর্বোচ্চ ব্যবহার: {limit} জন","hi":"✅ गिफ्ट कोड बन गया।\nकोड: {code}\nक्रेडिट: ${amount}\nअधिकतम उपयोग: {limit}","ur":"✅ گفٹ کوڈ بن گیا۔\nکوڈ: {code}\nکریڈٹ: ${amount}\nزیادہ سے زیادہ استعمال: {limit}","ar":"✅ تم إنشاء رمز الهدية.\nالرمز: {code}\nالرصيد: ${amount}\nالحد الأقصى للاستخدام: {limit}"},
"gift_invalid_code": {"en":"Code must be 4–40 characters using letters, numbers, or hyphens. Try again:","bn":"কোড ৪–৪০ অক্ষরের হতে হবে; ইংরেজি অক্ষর, সংখ্যা বা হাইফেন ব্যবহার করুন। আবার লিখুন:","hi":"कोड 4–40 अक्षरों का होना चाहिए; अक्षर, अंक या हाइफ़न इस्तेमाल करें। फिर लिखें:","ur":"کوڈ 4–40 حروف کا ہونا چاہیے؛ حروف، اعداد یا ہائفن استعمال کریں۔ دوبارہ درج کریں:","ar":"يجب أن يتكون الرمز من 4 إلى 40 حرفًا أو رقمًا أو شرطة. حاول مرة أخرى:"},
"gift_code_exists": {"en":"That gift code already exists. Enter a different code:","bn":"এই গিফট কোডটি আগে থেকেই আছে। অন্য কোড লিখুন:","hi":"यह गिफ्ट कोड पहले से मौजूद है। दूसरा लिखें:","ur":"یہ گفٹ کوڈ پہلے سے موجود ہے۔ دوسرا درج کریں:","ar":"رمز الهدية موجود بالفعل. أدخل رمزًا آخر:"},
"referral_amount_prompt": {"en":"Enter the referral commission in BDT (default 2):","bn":"রেফারেল কমিশনের পরিমাণ BDT-তে লিখুন (ডিফল্ট ২):","hi":"रेफ़रल कमीशन BDT में लिखें (डिफ़ॉल्ट 2):","ur":"ریفرل کمیشن BDT میں درج کریں (ڈیفالٹ 2):","ar":"أدخل عمولة الإحالة بعملة BDT (الافتراضي 2):"},
"referral_amount_saved": {"en":"Referral commission updated to {amount} BDT.","bn":"রেফারেল কমিশন {amount} টাকা নির্ধারণ করা হয়েছে।","hi":"रेफ़रल कमीशन {amount} BDT कर दिया गया।","ur":"ریفرل کمیشن {amount} BDT مقرر کر دیا گیا۔","ar":"تم تحديث عمولة الإحالة إلى {amount} BDT."},
"referral_link": {"en":"Invite friends with this link. You receive {amount} BDT when they join the channel and pass verification:\n{link}","bn":"এই লিংক দিয়ে বন্ধুদের আমন্ত্রণ করুন। তারা চ্যানেলে যোগ দিয়ে যাচাই সম্পন্ন করলে আপনি {amount} টাকা পাবেন:\n{link}","hi":"इस लिंक से दोस्तों को आमंत्रित करें। चैनल जॉइन करके सत्यापन पूरा करने पर आपको {amount} BDT मिलेंगे:\n{link}","ur":"اس لنک سے دوستوں کو مدعو کریں۔ چینل جوائن کرکے تصدیق مکمل کرنے پر آپ کو {amount} BDT ملیں گے:\n{link}","ar":"ادعُ أصدقاءك بهذا الرابط. ستحصل على {amount} BDT عند انضمامهم للقناة وإكمال التحقق:\n{link}"},
}

def tr(key, lang="en", **kwargs):
    lang = lang if lang in LANGUAGES else "en"
    value = TRANSLATIONS.get(key, TEXT.get(key, {}))
    if isinstance(value, dict):
        value = value.get(lang, value.get("en", key))
    override = setting("msg_override:" + key + ":" + lang, "")
    if override:
        value = override
    class _SafeFormat(dict):
        def __missing__(self, name):
            return "{" + name + "}"
    return str(value).format_map(_SafeFormat(kwargs))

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
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        cols = {r["name"] for r in con.execute("PRAGMA table_info(users)")}
        if "language" not in cols:
            con.execute("ALTER TABLE users ADD COLUMN language TEXT NOT NULL DEFAULT ''")
        if "channel_verified" not in cols:
            con.execute("ALTER TABLE users ADD COLUMN channel_verified INTEGER NOT NULL DEFAULT 0")
        if "referred_by" not in cols:
            con.execute("ALTER TABLE users ADD COLUMN referred_by INTEGER")
        con.execute("""CREATE TABLE IF NOT EXISTS profiles(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            profile_code TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
            profile_type TEXT NOT NULL, birth_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT, reviewed_by INTEGER)""")
        con.execute("""CREATE TABLE IF NOT EXISTS generated_values(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            value_hash TEXT NOT NULL,
            value_text TEXT NOT NULL DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(kind, value_hash))""")
        # Seed name history from existing NEW MAIL records so old names are not reused.
        for existing in con.execute("SELECT DISTINCT display_name FROM profiles WHERE profile_type='NEW MAIL' AND display_name<>''"):
            name = existing["display_name"].strip()
            if name:
                digest = hashlib.sha256(name.casefold().encode("utf-8")).hexdigest()
                con.execute("INSERT OR IGNORE INTO generated_values(kind,value_hash,value_text) VALUES('name',?,?)", (digest,name))
        con.execute("""CREATE TABLE IF NOT EXISTS xgodo_task_links(
            task_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            job_id TEXT NOT NULL DEFAULT '',
            last_status TEXT NOT NULL DEFAULT '',
            last_updated TEXT NOT NULL DEFAULT '',
            linked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            linked_by INTEGER NOT NULL
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS demo_jobs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            demo_email TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('submitted','pending','processing','approved','rejected')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            reviewed_by INTEGER
        )""")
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
            reviewed_at TEXT, reviewed_by INTEGER)""")
        con.execute("""CREATE TABLE IF NOT EXISTS gift_cards(
            code TEXT PRIMARY KEY, amount_usd REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, redeemed_by INTEGER, redeemed_at TEXT,
            max_uses INTEGER NOT NULL DEFAULT 1, uses_count INTEGER NOT NULL DEFAULT 0)""")
        gift_cols = {r["name"] for r in con.execute("PRAGMA table_info(gift_cards)")}
        if "max_uses" not in gift_cols:
            con.execute("ALTER TABLE gift_cards ADD COLUMN max_uses INTEGER NOT NULL DEFAULT 1")
        if "uses_count" not in gift_cols:
            con.execute("ALTER TABLE gift_cards ADD COLUMN uses_count INTEGER NOT NULL DEFAULT 0")
        con.execute("""CREATE TABLE IF NOT EXISTS gift_redemptions(
            code TEXT NOT NULL, user_id INTEGER NOT NULL, redeemed_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(code,user_id))""")
        con.execute("""CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS wallet_deductions(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            amount_usd REAL NOT NULL, reason TEXT NOT NULL, admin_id INTEGER NOT NULL,
            balance_after REAL NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS admin_balance_adjustments(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, direction TEXT NOT NULL,
            amount_usd REAL NOT NULL, admin_id INTEGER NOT NULL, balance_after REAL NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("""CREATE TABLE IF NOT EXISTS referral_credits(
            referred_user_id INTEGER PRIMARY KEY, referrer_user_id INTEGER NOT NULL,
            reward_usd REAL NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('referral_reward_bdt','2')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('usd_rate','120')")
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('minimum_withdrawal','1')")

def setting(key, default="0"):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default

def set_setting(key, value):
    with db() as con:
        con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

def money(value):
    return f"${float(value):.2f}"

def is_admin(uid):
    return uid in ADMIN_IDS

def get_language(uid):
    with db() as con:
        row = con.execute("SELECT language FROM users WHERE user_id=?", (uid,)).fetchone()
    return row["language"] if row and row["language"] in LANGUAGES else ""

def remember_user(update: Update):
    u = update.effective_user
    with db() as con:
        con.execute(
            "INSERT INTO users(user_id,username,first_name) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username,first_name=excluded.first_name",
            (u.id, u.username or "", u.first_name or "")
        )

def set_language(uid, lang):
    if lang not in LANGUAGES:
        return
    with db() as con:
        con.execute("UPDATE users SET language=? WHERE user_id=?", (lang, uid))

def language_keyboard(lang="en", codes=None):
    lang = lang if lang in LANGUAGE_UI else "en"
    selected = list(codes) if codes is not None else list(LANGUAGES)
    rows = [[LANGUAGE_UI[lang]["search"]]]
    row = []
    for code in selected:
        row.append(LANGUAGES[code])
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def search_language_codes(query):
    q = query.casefold().strip()
    aliases = {
        "en": ("en", "english", "eng"),
        "bn": ("bn", "bangla", "bengali", "বাংলা"),
        "hi": ("hi", "hindi", "हिन्दी", "हिंदी"),
        "ur": ("ur", "urdu", "اردو"),
        "ar": ("ar", "arabic", "العربية", "عربي"),
    }
    return [
        code for code, names in aliases.items()
        if any(q in name.casefold() or name.casefold() in q for name in names)
        or q in LANGUAGES[code].casefold()
    ]

def lang_from_button(value):
    for code, label in LANGUAGES.items():
        if value == label:
            return code
    return None

def menu(lang, admin=False):
    rows = [
        [tr("create_mail",lang), tr("add_tasks",lang)],
        [tr("user_panel",lang), tr("wallet",lang)],
        [tr("gift_card",lang), tr("withdraw",lang)],
        [tr("referral",lang)],
        [tr("language_button",lang)]
    ]
    if admin:
        rows[-1].append(tr("admin_panel",lang))
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def profile_menu(lang):
    return ReplyKeyboardMarkup([[tr("old_mail",lang), tr("new_mail",lang)], [tr("back",lang)]], resize_keyboard=True)

def back_menu(lang):
    return ReplyKeyboardMarkup([[tr("back",lang)]],resize_keyboard=True)

def admin_menu(lang):
    return ReplyKeyboardMarkup([
        [tr("admin_new_mail",lang),tr("admin_5h_mail",lang)],
        [tr("admin_1d_mail",lang),tr("admin_4d_mail",lang)],
        ["📊 DEMO JOB TRACKER"],
        [tr("admin_pending_tasks",lang),tr("admin_withdrawals",lang)],
        [tr("admin_members",lang)],
        [tr("admin_make_gift",lang),tr("admin_referral_reward",lang)],
        [tr("admin_member_balance",lang)],
        [tr("admin_edit_messages",lang)],
        [tr("back",lang)]
    ],resize_keyboard=True)

async def notify_admins(context, key, **kwargs):
    for admin_id in ADMIN_IDS:
        try:
            await context.bot.send_message(chat_id=admin_id, text=tr(key,get_language(admin_id),**kwargs))
        except Exception:
            log.exception("Could not notify admin %s", admin_id)

async def notify_user(context, user_id, key, **kwargs):
    try:
        await context.bot.send_message(chat_id=user_id, text=tr(key,get_language(user_id),**kwargs))
    except Exception:
        log.exception("Could not notify user %s", user_id)

def profile_name():
    first = ["Alex","Jordan","Taylor","Morgan","Casey","Riley","Avery","Jamie","Cameron","Robin"]
    last = ["Parker","Bennett","Hayes","Brooks","Reed","Morgan","Bailey","Carter","Ellis","Wells"]
    return f"{secrets.choice(first)} {secrets.choice(last)}"

def fake_birth_date():
    month = secrets.randbelow(12) + 1
    day = secrets.randbelow(calendar.monthrange(2000,month)[1]) + 1
    return date(2000,month,day).isoformat()

def fake_demo_password():
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    return "".join(secrets.choice(alphabet) for _ in range(14))

def reserve_unique_new_mail_values(include_name, include_password):
    """Allocate globally unique fictional demo values; only password hashes are stored."""
    first = ["Alex","Jordan","Taylor","Morgan","Casey","Riley","Avery","Jamie","Cameron","Robin"]
    last = ["Parker","Bennett","Hayes","Brooks","Reed","Morgan","Bailey","Carter","Ellis","Wells"]
    with db() as con:
        name = ""
        if include_name:
            for attempt in range(500):
                base = f"{secrets.choice(first)} {secrets.choice(last)}"
                candidate = base if attempt < 100 else f"{base} {secrets.randbelow(900000)+100000}"
                digest = hashlib.sha256(candidate.casefold().encode("utf-8")).hexdigest()
                try:
                    con.execute("INSERT INTO generated_values(kind,value_hash,value_text) VALUES('name',?,?)", (digest,candidate))
                    name = candidate
                    break
                except sqlite3.IntegrityError:
                    continue
            if not name:
                raise RuntimeError("Could not allocate a unique demo name.")
        password = ""
        if include_password:
            alphabet = string.ascii_letters + string.digits + "!@#$%"
            for _ in range(100):
                candidate = "".join(secrets.choice(alphabet) for _ in range(14))
                digest = hashlib.sha256(candidate.encode("utf-8")).hexdigest()
                try:
                    con.execute("INSERT INTO generated_values(kind,value_hash) VALUES('password',?)", (digest,))
                    password = candidate
                    break
                except sqlite3.IntegrityError:
                    continue
            if not password:
                raise RuntimeError("Could not allocate a unique demo password.")
    return name, password

def render_new_mail_template(lang, code, pid, name, dob, password):
    template = tr("new_mail_template", lang, id=pid, code=code, name=name, dob=dob)
    values = {
        "AUTO_NAME": name,
        "AUTO_DOB": dob,
        "AUTO_PASSWORD": password,
    }
    for token, value in values.items():
        template = template.replace("{" + token + "}", value)
    return template

def join_keyboard(lang):
    labels = {
        "en": ("📢 JOIN CHANNEL", "✅ I HAVE JOINED"),
        "bn": ("📢 চ্যানেলে যোগ দিন", "✅ যোগ দিয়েছি"),
        "hi": ("📢 चैनल से जुड़ें", "✅ मैं जुड़ गया/गई"),
        "ur": ("📢 چینل جوائن کریں", "✅ میں جوائن کر چکا/چکی ہوں"),
        "ar": ("📢 انضم إلى القناة", "✅ لقد انضممت"),
    }
    join_text, verify_text = labels.get(lang, labels["en"])
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(join_text, url=JOIN_CHANNEL_URL)],
        [InlineKeyboardButton(verify_text, callback_data="verify_channel")]
    ])

def join_prompt(lang):
    messages = {
        "en": "📢 Please join our Telegram channel first, then tap “I HAVE JOINED”.",
        "bn": "📢 প্রথমে আমাদের Telegram চ্যানেলে যোগ দিন, তারপর “যোগ দিয়েছি” বাটনে চাপ দিন।",
        "hi": "📢 पहले हमारे Telegram चैनल से जुड़ें, फिर “मैं जुड़ गया/गई” बटन दबाएँ।",
        "ur": "📢 پہلے ہمارے Telegram چینل میں شامل ہوں، پھر “میں جوائن کر چکا/چکی ہوں” دبائیں۔",
        "ar": "📢 يرجى الانضمام إلى قناة Telegram أولاً، ثم اضغط على «لقد انضممت».",
    }
    return messages.get(lang, messages["en"])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    remember_user(update)
    context.user_data.clear()
    uid = update.effective_user.id
    if context.args:
        try:
            referrer = int(context.args[0])
            if referrer != uid:
                with db() as con:
                    con.execute("UPDATE users SET referred_by=? WHERE user_id=? AND referred_by IS NULL AND channel_verified=0", (referrer, uid))
        except (ValueError, TypeError):
            pass
    lang = get_language(uid)
    if not lang:
        await update.message.reply_text(tr("choose_language", "en"), reply_markup=language_keyboard("en"))
        return
    with db() as con:
        row = con.execute("SELECT channel_verified FROM users WHERE user_id=?", (uid,)).fetchone()
    if not row or not row["channel_verified"]:
        await update.message.reply_text(join_prompt(lang), reply_markup=join_keyboard(lang))
        return
    await update.message.reply_text(tr("welcome", lang), reply_markup=menu(lang, is_admin(uid)))

async def verify_channel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    lang = get_language(uid) or "en"
    progress_labels = {
        "en": ("⏳ Verifying membership", "✅ DONE"),
        "bn": ("⏳ সদস্যপদ যাচাই করা হচ্ছে", "✅ সম্পন্ন"),
        "hi": ("⏳ सदस्यता सत्यापित हो रही है", "✅ पूरा हुआ"),
        "ur": ("⏳ رکنیت کی تصدیق ہو رہی ہے", "✅ مکمل"),
        "ar": ("⏳ جارٍ التحقق من العضوية", "✅ تم"),
    }
    progress_text, done_text = progress_labels.get(lang, progress_labels["en"])
    try:
        await query.edit_message_text(f"{progress_text}... 0%")
    except Exception:
        log.exception("Could not show verification loading animation for user %s", uid)
    try:
        member = await context.bot.get_chat_member(chat_id=JOIN_CHANNEL, user_id=uid)
        joined = member.status in ("member", "administrator", "creator") or (
            member.status == "restricted" and getattr(member, "is_member", False)
        )
    except Exception:
        log.exception("Channel membership check failed for user %s", uid)
        failures = {
            "en": "⚠️ Could not verify membership. Please try again.",
            "bn": "⚠️ সদস্যপদ যাচাই করা যায়নি। আবার চেষ্টা করুন।",
            "hi": "⚠️ सदस्यता सत्यापित नहीं हो सकी। फिर प्रयास करें।",
            "ur": "⚠️ رکنیت کی تصدیق نہیں ہو سکی۔ دوبارہ کوشش کریں۔",
            "ar": "⚠️ تعذر التحقق من العضوية. حاول مرة أخرى.",
        }
        await query.edit_message_text(join_prompt(lang) + "\n\n" + failures.get(lang, failures["en"]), reply_markup=join_keyboard(lang))
        return
    if not joined:
        not_joined = {
            "en": "❌ Membership not detected. Join the channel and try again.",
            "bn": "❌ চ্যানেলে যোগ দেওয়া শনাক্ত হয়নি। যোগ দিয়ে আবার চেষ্টা করুন।",
            "hi": "❌ चैनल सदस्यता नहीं मिली। जुड़कर फिर प्रयास करें।",
            "ur": "❌ چینل کی رکنیت نہیں ملی۔ جوائن کرکے دوبارہ کوشش کریں۔",
            "ar": "❌ لم يتم العثور على عضويتك. انضم إلى القناة وحاول مرة أخرى.",
        }
        await query.edit_message_text(join_prompt(lang) + "\n\n" + not_joined.get(lang, not_joined["en"]), reply_markup=join_keyboard(lang))
        return
    referrer_id = None
    credited_bdt = 0.0
    with db() as con:
        con.execute("UPDATE users SET channel_verified=1 WHERE user_id=?", (uid,))
        ref = con.execute("SELECT referred_by FROM users WHERE user_id=?", (uid,)).fetchone()
        if ref and ref["referred_by"] and ref["referred_by"] != uid:
            reward_bdt = float(setting("referral_reward_bdt", "2"))
            bdt_rate = float(setting("fx_BDT", str(CURRENCY_BY_LANG["bn"][2])))
            reward_usd = reward_bdt / bdt_rate
            inserted = con.execute(
                "INSERT OR IGNORE INTO referral_credits(referred_user_id,referrer_user_id,reward_usd) VALUES(?,?,?)",
                (uid, ref["referred_by"], reward_usd)
            )
            if inserted.rowcount == 1:
                con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?", (reward_usd, ref["referred_by"]))
                referrer_id = ref["referred_by"]
                credited_bdt = reward_bdt
    for pct in (5, 25, 50, 75, 80, 90, 100):
        try:
            await query.edit_message_text(f"{progress_text}... {pct}%")
            await asyncio.sleep(0.45)
        except Exception:
            break
    try:
        await query.edit_message_text(done_text)
    except Exception:
        pass
    await context.bot.send_message(chat_id=uid, text=tr("welcome", lang), reply_markup=menu(lang, is_admin(uid)))
    if referrer_id:
        ref_lang = get_language(referrer_id) or "en"
        notices = {
            "en": f"🎉 Referral verified! {credited_bdt:g} BDT commission has been added to your wallet.",
            "bn": f"🎉 আপনার রেফার করা সদস্য চ্যানেলে যোগ দিয়ে যাচাই সম্পন্ন করেছে। আপনার ওয়ালেটে {credited_bdt:g} টাকা কমিশন যোগ হয়েছে।",
            "hi": f"🎉 आपके रेफ़रल ने चैनल जॉइन करके सत्यापन पूरा किया। आपके वॉलेट में {credited_bdt:g} BDT कमीशन जोड़ा गया।",
            "ur": f"🎉 آپ کے ریفرل نے چینل جوائن کرکے تصدیق مکمل کی۔ آپ کے والٹ میں {credited_bdt:g} BDT کمیشن شامل کیا گیا۔",
            "ar": f"🎉 أكمل الشخص الذي دعوته الانضمام والتحقق. تمت إضافة عمولة {credited_bdt:g} BDT إلى محفظتك.",
        }
        try:
            await context.bot.send_message(chat_id=referrer_id, text=notices.get(ref_lang, notices["en"]))
        except Exception:
            log.exception("Could not notify referrer %s", referrer_id)

async def language_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    remember_user(update)
    lang = get_language(update.effective_user.id) or "en"
    await update.message.reply_text(tr("choose_language",lang),reply_markup=language_keyboard(lang))

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang=get_language(update.effective_user.id)
    if not lang:
        await update.message.reply_text(tr("choose_language","en"),reply_markup=language_keyboard())
        return
    with db() as con:
        verified = con.execute("SELECT channel_verified FROM users WHERE user_id=?", (update.effective_user.id,)).fetchone()
    if not verified or not verified["channel_verified"]:
        await update.message.reply_text(join_prompt(lang),reply_markup=join_keyboard(lang)); return
    await update.message.reply_text(tr("help_text",lang),reply_markup=menu(lang,is_admin(update.effective_user.id)))

def local_currency(lang):
    code, symbol, default_rate = CURRENCY_BY_LANG.get(lang, CURRENCY_BY_LANG["en"])
    rate = float(setting("fx_" + code, str(default_rate)))
    return code, symbol, rate

async def show_wallet(update, uid):
    lang=get_language(uid) or "en"
    with db() as con:
        row=con.execute("SELECT balance_usd FROM users WHERE user_id=?",(uid,)).fetchone()
    balance=float(row["balance_usd"]) if row else 0
    code, symbol, rate = local_currency(lang)
    await update.message.reply_text(
        f"{tr('wallet_title',lang)}\n"
        f"₮ {balance:.4f} USDT\n"
        f"{tr('local_balance',lang,currency=code)}: {symbol}{balance*rate:,.2f}\n\n"
        f"ℹ️ {tr('exchange_note',lang)}",
        reply_markup=menu(lang,is_admin(uid))
    )


def message_editor_language_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(LANGUAGES["en"], callback_data="msg_edit:lang:en"),
         InlineKeyboardButton(LANGUAGES["bn"], callback_data="msg_edit:lang:bn")],
        [InlineKeyboardButton(LANGUAGES["hi"], callback_data="msg_edit:lang:hi"),
         InlineKeyboardButton(LANGUAGES["ur"], callback_data="msg_edit:lang:ur")],
        [InlineKeyboardButton(LANGUAGES["ar"], callback_data="msg_edit:lang:ar")]
    ])

def message_editor_keyboard(lang, page=0):
    keys = sorted(set(TRANSLATIONS) | set(TEXT))
    page_size = 8
    start = page * page_size
    rows = [[InlineKeyboardButton("✏️ " + key[:48], callback_data=f"msg_edit:pick:{lang}:{key}")]
            for key in keys[start:start + page_size]]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Previous", callback_data=f"msg_edit:page:{lang}:{page-1}"))
    if start + page_size < len(keys):
        nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"msg_edit:page:{lang}:{page+1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("✖️ Close", callback_data="msg_edit:cancel")])
    return InlineKeyboardMarkup(rows)

async def message_editor_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id
    if not is_admin(uid):
        await query.answer("Admin only.", show_alert=True)
        return
    await query.answer()
    data = query.data or ""
    parts = data.split(":")
    if data == "msg_edit:cancel":
        for key in ("awaiting_message_edit", "message_edit_key", "message_edit_lang", "message_edit_pending", "message_edit_draft"):
            context.user_data.pop(key, None)
        await query.edit_message_text("Message editor closed.")
        return
    if len(parts) >= 3 and parts[1] == "lang":
        lang = parts[2] if parts[2] in LANGUAGES else "en"
        context.user_data["message_editor_lang"] = lang
        await query.edit_message_text(
            f"📝 ALL MESSAGE EDIT — {LANGUAGES[lang]}\nযে মেসেজটি পরিবর্তন করতে চান সেটি নির্বাচন করুন:",
            reply_markup=message_editor_keyboard(lang, 0)
        )
        return
    if len(parts) >= 4 and parts[1] == "page":
        lang = parts[2] if parts[2] in LANGUAGES else "en"
        page = max(0, int(parts[3]))
        await query.edit_message_reply_markup(reply_markup=message_editor_keyboard(lang, page))
        return
    if len(parts) >= 4 and parts[1] == "pick":
        lang = parts[2] if parts[2] in LANGUAGES else "en"
        key = ":".join(parts[3:])
        if key not in TRANSLATIONS and key not in TEXT:
            await query.edit_message_text("Message key not found.")
            return
        defaults = TRANSLATIONS.get(key, TEXT.get(key, key))
        if isinstance(defaults, dict):
            defaults = defaults.get(lang, defaults.get("en", key))
        old = setting("msg_override:" + key + ":" + lang, str(defaults))
        context.user_data["awaiting_message_edit"] = True
        context.user_data["message_edit_key"] = key
        context.user_data["message_edit_lang"] = lang
        context.user_data.pop("message_edit_pending", None)
        context.user_data["message_edit_draft"] = ""
        token_help = (
            "\n\nঅটো জেনারেট কমান্ড:\n{AUTO_NAME} = নতুন কাল্পনিক Gmail নাম\n{AUTO_PASSWORD} = নতুন ১৪ অক্ষরের ডেমো পাসওয়ার্ড\n{AUTO_DOB} = নতুন কাল্পনিক জন্মতারিখ\n"
            "নিচের বাটনে চাপলে কমান্ডটি মেসেজে যোগ হবে। যে কমান্ড রাখবেন শুধু সেই তথ্যই তৈরি হবে।"
            if key == "new_mail_template" else ""
        )
        edit_keyboard = (
            ReplyKeyboardMarkup([
                ["{AUTO_NAME}", "{AUTO_PASSWORD}"],
                ["{AUTO_DOB}"],
                ["💾 PREVIEW / SAVE", "⬅️ BACK"]
            ], resize_keyboard=True)
            if key == "new_mail_template"
            else ReplyKeyboardMarkup([["⬅️ BACK"]], resize_keyboard=True)
        )
        await query.message.reply_text(
            f"🧾 Message: {key}\n\nপুরানো মেসেজ:\n{old}{token_help}\n\nনতুন মেসেজ লিখুন। অটো কমান্ড যোগ করতে নিচের বাটন চাপুন।",
            reply_markup=edit_keyboard
        )
        return
    if data == "msg_edit:save":
        key = context.user_data.get("message_edit_key")
        lang = context.user_data.get("message_edit_lang")
        pending = context.user_data.get("message_edit_pending")
        if not (key and lang and pending is not None):
            await query.edit_message_text("No pending message to save.")
            return
        set_setting("msg_override:" + key + ":" + lang, pending)
        for name in ("awaiting_message_edit", "message_edit_key", "message_edit_lang", "message_edit_pending", "message_edit_draft"):
            context.user_data.pop(name, None)
        await query.edit_message_text("✅ নতুন মেসেজ SAVE হয়েছে। এখন থেকে এই ভাষার ব্যবহারকারীরা আপডেট করা মেসেজ দেখবে।")
        return

async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    remember_user(update)
    msg=(update.message.text or "").strip()
    uid=update.effective_user.id
    lang=get_language(uid)
    chosen=lang_from_button(msg)
    if chosen:
        context.user_data.pop("search_language", None)
        set_language(uid,chosen)
        lang=chosen
        with db() as con:
            verified = con.execute("SELECT channel_verified FROM users WHERE user_id=?", (uid,)).fetchone()
        if verified and verified["channel_verified"]:
            await update.message.reply_text(tr("language_saved",lang,language=LANGUAGES[chosen])+"\n\n"+tr("welcome",lang),reply_markup=menu(lang,is_admin(uid)))
        else:
            await update.message.reply_text(tr("language_saved",lang,language=LANGUAGES[chosen])+"\n\n"+join_prompt(lang),reply_markup=join_keyboard(lang))
        return
    ui_lang = lang or "en"
    if msg == LANGUAGE_UI[ui_lang]["search"]:
        context.user_data["search_language"] = True
        await update.message.reply_text(LANGUAGE_UI[ui_lang]["prompt"],reply_markup=ReplyKeyboardMarkup([[tr("back",ui_lang)]],resize_keyboard=True))
        return
    if context.user_data.pop("search_language", False):
        matches = search_language_codes(msg)
        if matches:
            await update.message.reply_text(tr("choose_language",ui_lang),reply_markup=language_keyboard(ui_lang,matches))
        else:
            await update.message.reply_text(LANGUAGE_UI[ui_lang]["none"],reply_markup=language_keyboard(ui_lang))
        return
    if not lang:
        await update.message.reply_text(tr("choose_language","en"),reply_markup=language_keyboard("en"))
        return
    with db() as con:
        verified = con.execute("SELECT channel_verified FROM users WHERE user_id=?", (uid,)).fetchone()
    if not verified or not verified["channel_verified"]:
        await update.message.reply_text(join_prompt(lang),reply_markup=join_keyboard(lang)); return

    labels = {
        "back":tr("back",lang),"create":tr("create_mail",lang),"old":tr("old_mail",lang),"new":tr("new_mail",lang),
        "tasks":tr("add_tasks",lang),"panel":tr("user_panel",lang),"wallet":tr("wallet",lang),
        "gift":tr("gift_card",lang),"withdraw":tr("withdraw",lang),"language":tr("language_button",lang),
        "admin":tr("admin_panel",lang),"profiles":tr("admin_pending_profiles",lang),"demo_jobs":"📊 DEMO JOB TRACKER",
        "pending_tasks":tr("admin_pending_tasks",lang),"withdrawals":tr("admin_withdrawals",lang),"members":tr("admin_members",lang),
        "make_gift":tr("admin_make_gift",lang),"referral_reward":tr("admin_referral_reward",lang),"debit":tr("admin_debit",lang),"member_balance":tr("admin_member_balance",lang),
        "new_mail_box":tr("admin_new_mail",lang),"mail_5h":tr("admin_5h_mail",lang),"mail_1d":tr("admin_1d_mail",lang),"mail_4d":tr("admin_4d_mail",lang),"referral":tr("referral",lang)
    }
    if context.user_data.get("awaiting_message_edit") and is_admin(uid):
        if msg == "⬅️ BACK":
            for name in ("awaiting_message_edit", "message_edit_key", "message_edit_lang", "message_edit_pending", "message_edit_draft"):
                context.user_data.pop(name, None)
            await update.message.reply_text("Message editing cancelled.", reply_markup=admin_menu(lang))
            return
        key = context.user_data.get("message_edit_key")
        if key == "new_mail_template":
            if msg in ("💾 PREVIEW / SAVE", "SAVE", "💾 SAVE DRAFT"):
                draft = context.user_data.get("message_edit_draft", "").strip()
                if not draft:
                    await update.message.reply_text("নতুন মেসেজ খালি রাখা যাবে না। আগে মেসেজ লিখুন।")
                    return
                context.user_data["message_edit_pending"] = draft[:4000]
                await update.message.reply_text(
                    "নতুন মেসেজের প্রিভিউ:\\n\\n" + draft[:4000] + "\\n\\nসেভ করতে নিচের SAVE বাটনে চাপ দিন।",
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton("💾 SAVE", callback_data="msg_edit:save"),
                        InlineKeyboardButton("✖️ CANCEL", callback_data="msg_edit:cancel")
                    ]])
                )
                return
            if not msg:
                await update.message.reply_text("মেসেজের লেখা বা অটো কমান্ড যোগ করুন।")
                return
            draft = context.user_data.get("message_edit_draft", "")
            separator = "" if msg in ("{AUTO_NAME}", "{AUTO_PASSWORD}", "{AUTO_DOB}") else ("\n" if draft else "")
            context.user_data["message_edit_draft"] = (draft + separator + msg)[:4000]
            await update.message.reply_text(
                "বর্তমান ড্রাফট:\\n" + context.user_data["message_edit_draft"] +
                "\\n\\nআরও লেখা/কমান্ড যোগ করুন। শেষ হলে 💾 PREVIEW / SAVE চাপুন।"
            )
            return
        if not msg:
            await update.message.reply_text("নতুন মেসেজ খালি রাখা যাবে না। আবার লিখুন:")
            return
        context.user_data["message_edit_pending"] = msg[:4000]
        await update.message.reply_text(
            "নতুন মেসেজের প্রিভিউ:\\n\\n" + msg[:4000] + "\\n\\nসেভ করতে নিচের SAVE বাটনে চাপ দিন।",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("💾 SAVE", callback_data="msg_edit:save"),
                InlineKeyboardButton("✖️ CANCEL", callback_data="msg_edit:cancel")
            ]])
        )
        return
    if msg == tr("admin_edit_messages",lang) and is_admin(uid):
        await update.message.reply_text(
            "কোন ভাষার মেসেজ এডিট করবেন নির্বাচন করুন:",
            reply_markup=message_editor_language_keyboard()
        )
        return
    if msg in ("⬅️ BACK", labels["back"]):
        context.user_data.clear()
        await update.message.reply_text(tr("main_menu",lang),reply_markup=menu(lang,is_admin(uid))); return
    if context.user_data.get("admin_gift_step") == "code" and is_admin(uid):
        code = msg.strip().upper()
        if not (4 <= len(code) <= 40 and all(ch.isalnum() or ch == "-" for ch in code)):
            await update.message.reply_text(tr("gift_invalid_code",lang)); return
        with db() as con:
            exists = con.execute("SELECT 1 FROM gift_cards WHERE code=?", (code,)).fetchone()
        if exists:
            await update.message.reply_text(tr("gift_code_exists",lang)); return
        context.user_data["gift_code"] = code
        context.user_data["admin_gift_step"] = "amount"
        await update.message.reply_text(tr("gift_amount_prompt",lang)); return
    if context.user_data.get("admin_gift_step") == "amount" and is_admin(uid):
        try:
            amount = round(float(msg), 2)
            if amount <= 0: raise ValueError()
        except ValueError:
            await update.message.reply_text(tr("invalid_amount",lang)); return
        context.user_data["gift_amount"] = amount
        context.user_data["admin_gift_step"] = "limit"
        await update.message.reply_text(tr("gift_limit_prompt",lang)); return
    if context.user_data.get("admin_gift_step") == "limit" and is_admin(uid):
        try:
            limit = int(msg)
            if limit < 1: raise ValueError()
        except ValueError:
            await update.message.reply_text(tr("gift_limit_prompt",lang)); return
        code = context.user_data["gift_code"]
        amount = context.user_data["gift_amount"]
        try:
            with db() as con:
                con.execute("INSERT INTO gift_cards(code,amount_usd,max_uses,uses_count) VALUES(?,?,?,0)", (code, amount, limit))
        except sqlite3.IntegrityError:
            context.user_data["admin_gift_step"] = "code"
            await update.message.reply_text(tr("gift_code_exists",lang)); return
        context.user_data.clear()
        await update.message.reply_text(tr("gift_created_admin",lang,code=code,amount=f"{amount:.2f}",limit=limit),reply_markup=admin_menu(lang)); return
    if context.user_data.get("member_balance_step") and msg in ("⬅️ BACK", labels["back"]) and is_admin(uid):
        for k in ("member_balance_step","balance_target","balance_direction","balance_amount"):
            context.user_data.pop(k,None)
        await update.message.reply_text("Balance adjustment cancelled.",reply_markup=admin_menu(lang)); return
    if context.user_data.get("new_mail_search_step") and msg in ("⬅️ BACK", labels["back"]) and is_admin(uid):
        context.user_data.pop("new_mail_search_step", None)
        await update.message.reply_text("NEW MAIL search cancelled.", reply_markup=admin_menu(lang)); return
    if msg == "🔎 SEARCH USER ID" and is_admin(uid):
        context.user_data["new_mail_search_step"] = "user"
        await update.message.reply_text("Send the member's Telegram User ID to check their NEW MAIL submissions:", reply_markup=back_menu(lang)); return
    if context.user_data.get("new_mail_search_step") == "user" and is_admin(uid):
        try:
            target = int(msg)
            if target <= 0: raise ValueError()
        except ValueError:
            await update.message.reply_text("Please enter a valid Telegram User ID:", reply_markup=back_menu(lang)); return
        with db() as con:
            counts = con.execute(
                "SELECT COUNT(*) AS total, "
                "SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) AS pending, "
                "SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) AS approved, "
                "SUM(CASE WHEN status='rejected' THEN 1 ELSE 0 END) AS rejected "
                "FROM profiles WHERE user_id=? AND profile_type='NEW MAIL'",
                (target,)
            ).fetchone()
            rows = con.execute(
                "SELECT id,profile_code,status,created_at FROM profiles "
                "WHERE user_id=? AND profile_type='NEW MAIL' "
                "ORDER BY datetime(created_at) DESC LIMIT 10",
                (target,)
            ).fetchall()
        context.user_data.pop("new_mail_search_step", None)
        total = int(counts["total"] or 0)
        if total:
            details = "\n".join(
                f"#{r['id']} | {r['profile_code']} | {r['status']} | {r['created_at']}"
                for r in rows
            )
            result = (
                f"📧 NEW MAIL SEARCH\nMember ID: {target}\n"
                f"Total submitted: {total}\n"
                f"Pending: {int(counts['pending'] or 0)} | Approved: {int(counts['approved'] or 0)} | Rejected: {int(counts['rejected'] or 0)}\n\n"
                f"Latest submissions (up to 10):\n{details}"
            )
        else:
            result = f"📧 NEW MAIL SEARCH\nMember ID: {target}\nTotal submitted: 0\nNo NEW MAIL records found."
        await update.message.reply_text(
            result,
            reply_markup=ReplyKeyboardMarkup([["🔎 SEARCH USER ID"], ["⬅️ BACK"]], resize_keyboard=True)
        ); return
    if context.user_data.get("member_balance_step") == "user" and is_admin(uid):
        try:
            target = int(msg)
            if target <= 0: raise ValueError()
        except ValueError:
            await update.message.reply_text(tr("debit_invalid_user",lang)); return
        with db() as con:
            member = con.execute("SELECT user_id,balance_usd FROM users WHERE user_id=?", (target,)).fetchone()
        if not member:
            await update.message.reply_text(tr("debit_invalid_user",lang)); return
        context.user_data["balance_target"] = target
        context.user_data["member_balance_step"] = "direction"
        await update.message.reply_text(
            f"Member ID: {target}\nCurrent balance: {money(member['balance_usd'])}\nChoose ADD (+) or DEDUCT (-):",
            reply_markup=ReplyKeyboardMarkup([["➕ ADD (+)", "➖ DEDUCT (-)"], ["⬅️ BACK"]],resize_keyboard=True)
        ); return
    if context.user_data.get("member_balance_step") == "direction" and is_admin(uid):
        if msg not in ("➕ ADD (+)", "➖ DEDUCT (-)"):
            await update.message.reply_text("Choose ADD (+) or DEDUCT (-):"); return
        context.user_data["balance_direction"] = "add" if msg.startswith("➕") else "deduct"
        context.user_data["member_balance_step"] = "amount"
        await update.message.reply_text("Enter amount in USDT:",reply_markup=back_menu(lang)); return
    if context.user_data.get("member_balance_step") == "amount" and is_admin(uid):
        try:
            amount = round(float(msg),2)
            if amount <= 0: raise ValueError()
        except ValueError:
            await update.message.reply_text(tr("debit_invalid_amount",lang)); return
        target = int(context.user_data["balance_target"])
        direction = context.user_data["balance_direction"]
        with db() as con:
            row = con.execute("SELECT balance_usd FROM users WHERE user_id=?",(target,)).fetchone()
        if not row:
            context.user_data["member_balance_step"] = "user"
            await update.message.reply_text(tr("debit_user_missing",lang)); return
        before = float(row["balance_usd"])
        if direction == "deduct" and amount > before:
            await update.message.reply_text(tr("debit_insufficient",lang,balance=money(before))); return
        after = before + amount if direction == "add" else before - amount
        context.user_data["balance_amount"] = amount
        context.user_data["member_balance_step"] = "confirm"
        action = "ADD" if direction == "add" else "DEDUCT"
        await update.message.reply_text(
            f"Confirm balance change?\nMember ID: {target}\nAction: {action}\nAmount: {money(amount)}\nNew balance: {money(after)}",
            reply_markup=ReplyKeyboardMarkup([["✅ CONFIRM", "✖️ CANCEL"], ["⬅️ BACK"]],resize_keyboard=True)
        ); return
    if context.user_data.get("member_balance_step") == "confirm" and is_admin(uid):
        if msg == "✖️ CANCEL":
            for k in ("member_balance_step","balance_target","balance_direction","balance_amount"):
                context.user_data.pop(k,None)
            await update.message.reply_text("Balance adjustment cancelled.",reply_markup=admin_menu(lang)); return
        if msg != "✅ CONFIRM":
            await update.message.reply_text("Press ✅ CONFIRM or ✖️ CANCEL."); return
        target = int(context.user_data["balance_target"])
        amount = float(context.user_data["balance_amount"])
        direction = context.user_data["balance_direction"]
        with db() as con:
            if direction == "add":
                changed = con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?",(amount,target))
            else:
                changed = con.execute("UPDATE users SET balance_usd=balance_usd-? WHERE user_id=? AND balance_usd>=?",(amount,target,amount))
            if changed.rowcount != 1:
                row = con.execute("SELECT balance_usd FROM users WHERE user_id=?",(target,)).fetchone()
                await update.message.reply_text(tr("debit_insufficient",lang,balance=money(row["balance_usd"] if row else 0)),reply_markup=admin_menu(lang)); return
            balance = con.execute("SELECT balance_usd FROM users WHERE user_id=?",(target,)).fetchone()["balance_usd"]
            con.execute("INSERT INTO admin_balance_adjustments(user_id,direction,amount_usd,admin_id,balance_after) VALUES(?,?,?,?,?)",
                        (target,direction,amount,uid,balance))
            if direction == "deduct":
                con.execute("INSERT INTO wallet_deductions(user_id,amount_usd,reason,admin_id,balance_after) VALUES(?,?,?,?,?)",
                            (target,amount,"Admin balance adjustment",uid,balance))
        for k in ("member_balance_step","balance_target","balance_direction","balance_amount"):
            context.user_data.pop(k,None)
        await update.message.reply_text(f"✅ Balance updated. Member {target}: {money(balance)}",reply_markup=admin_menu(lang))
        try:
            await context.bot.send_message(chat_id=target,text=f"Your wallet was {'credited' if direction == 'add' else 'debited'} by admin: {money(amount)}. New balance: {money(balance)}.")
        except Exception:
            log.exception("Could not notify member %s about balance adjustment",target)
        return
    if msg == labels["member_balance"] and is_admin(uid):
        context.user_data["member_balance_step"] = "user"
        for k in ("balance_target","balance_direction","balance_amount"):
            context.user_data.pop(k,None)
        await update.message.reply_text(tr("debit_user_prompt",lang),reply_markup=back_menu(lang)); return
    if context.user_data.get("admin_referral_step") and is_admin(uid):
        try:
            amount = float(msg)
            if amount <= 0: raise ValueError()
        except ValueError:
            await update.message.reply_text(tr("referral_amount_prompt",lang)); return
        set_setting("referral_reward_bdt", amount)
        context.user_data.pop("admin_referral_step",None)
        await update.message.reply_text(tr("referral_amount_saved",lang,amount=f"{amount:g}"),reply_markup=admin_menu(lang)); return
    if msg == labels["make_gift"] and is_admin(uid):
        context.user_data["admin_gift_step"] = "code"
        context.user_data.pop("gift_code",None)
        context.user_data.pop("gift_amount",None)
        await update.message.reply_text(tr("gift_code_prompt",lang),reply_markup=back_menu(lang)); return
    if msg == labels["referral_reward"] and is_admin(uid):
        context.user_data["admin_referral_step"] = True
        await update.message.reply_text(tr("referral_amount_prompt",lang),reply_markup=back_menu(lang)); return
    if msg == labels["referral"]:
        me = await context.bot.get_me()
        amount = float(setting("referral_reward_bdt","2"))
        link = f"https://t.me/{me.username}?start={uid}"
        await update.message.reply_text(tr("referral_link",lang,amount=f"{amount:g}",link=link),reply_markup=menu(lang,is_admin(uid))); return
    if msg=="⬅️ BACK":
        context.user_data.clear()
        await update.message.reply_text(tr("main_menu",lang),reply_markup=menu(lang,is_admin(uid))); return
    if msg==labels["back"]:
        context.user_data.clear()
        await update.message.reply_text(tr("main_menu",lang),reply_markup=menu(lang,is_admin(uid))); return
    if msg==labels["language"]:
        await update.message.reply_text(tr("choose_language",lang),reply_markup=language_keyboard()); return
    if msg==labels["create"]:
        await update.message.reply_text(tr("choose_category","en"),reply_markup=profile_menu(lang)); return
    if msg in (labels["old"],labels["new"]):
        selected_type = "OLD MAIL" if msg==labels["old"] else "NEW MAIL"
        if selected_type == "NEW MAIL":
            code = "SMV-" + secrets.token_hex(4).upper()
            current_template = tr("new_mail_template", lang)
            needs_name = "{AUTO_NAME}" in current_template
            needs_password = "{AUTO_PASSWORD}" in current_template
            display, password = reserve_unique_new_mail_values(needs_name, needs_password)
            dob = fake_birth_date() if "{AUTO_DOB}" in current_template else ""
            with db() as con:
                con.execute("INSERT INTO profiles(user_id,profile_code,display_name,profile_type,birth_date) VALUES(?,?,?,?,?)",
                            (uid, code, display, selected_type, dob))
                pid = con.execute("SELECT last_insert_rowid()").fetchone()[0]
            await update.message.reply_text(
                render_new_mail_template(lang, code, pid, display, dob, password),
                reply_markup=menu(lang,is_admin(uid))
            )
            await notify_admins(context,"admin_new_profile",id=pid,uid=uid,kind=selected_type,name=display or "Not generated",dob=dob or "Not generated")
            return
        context.user_data["profile_type"] = selected_type
        await update.message.reply_text(tr("enter_name",lang),reply_markup=ReplyKeyboardMarkup([["⬅️ BACK"]],resize_keyboard=True)); return
    if context.user_data.get("profile_type"):
        profile_type=context.user_data.pop("profile_type")
        display=profile_name() if msg.upper()=="AUTO" else msg[:80]
        code="SMV-"+secrets.token_hex(4).upper()
        dob=fake_birth_date()
        with db() as con:
            con.execute("INSERT INTO profiles(user_id,profile_code,display_name,profile_type,birth_date) VALUES(?,?,?,?,?)",(uid,code,display,profile_type,dob))
            pid=con.execute("SELECT last_insert_rowid()").fetchone()[0]
        await update.message.reply_text(tr("profile_submitted","en",id=pid,code=code,name=display,dob=dob),reply_markup=menu(lang,is_admin(uid)))
        await notify_admins(context,"admin_new_profile",id=pid,uid=uid,kind=profile_type,name=display,dob=dob)
        return
    if msg==labels["tasks"]:
        context.user_data["awaiting_task"]=True
        await update.message.reply_text(tr("task_prompt",lang),reply_markup=back_menu(lang)); return
    if context.user_data.pop("awaiting_task",False):
        with db() as con:
            cur=con.execute("INSERT INTO tasks(user_id,details) VALUES(?,?)",(uid,msg[:2000]))
            tid=cur.lastrowid
        await update.message.reply_text(tr("task_submitted",lang,id=tid),reply_markup=menu(lang,is_admin(uid)))
        await notify_admins(context,"admin_new_task",id=tid,uid=uid,details=msg[:1200]); return
    if msg in (labels["panel"],labels["wallet"]):
        with db() as con:
            p=con.execute("SELECT COUNT(*) n FROM profiles WHERE user_id=?",(uid,)).fetchone()["n"]
            t=con.execute("SELECT COUNT(*) n FROM tasks WHERE user_id=?",(uid,)).fetchone()["n"]
            b=con.execute("SELECT balance_usd FROM users WHERE user_id=?",(uid,)).fetchone()["balance_usd"]
        code, symbol, rate = local_currency(lang)
        await update.message.reply_text(
            f"{tr('user_panel_title',lang)}\n{tr('user_id',lang)}: {uid}\n"
            f"{tr('profile_requests',lang)}: {p}\n{tr('task_requests',lang)}: {t}\n"
            f"₮ {float(b):.4f} USDT\n{tr('local_balance',lang,currency=code)}: {symbol}{float(b)*rate:,.2f}",
            reply_markup=menu(lang,is_admin(uid))); return
    if msg==labels["gift"]:
        context.user_data["awaiting_gift"]=True
        await update.message.reply_text(tr("send_gift_code",lang),reply_markup=back_menu(lang)); return
    if context.user_data.pop("awaiting_gift",False):
        code=msg.strip().upper()
        with db() as con:
            card=con.execute("SELECT amount_usd,status,max_uses,uses_count FROM gift_cards WHERE code=?",(code,)).fetchone()
            if not card or card["status"]!="active" or card["uses_count"] >= card["max_uses"]:
                await update.message.reply_text(tr("invalid_gift",lang),reply_markup=menu(lang,is_admin(uid))); return
            try:
                con.execute("INSERT INTO gift_redemptions(code,user_id) VALUES(?,?)",(code,uid))
            except sqlite3.IntegrityError:
                await update.message.reply_text(tr("invalid_gift",lang),reply_markup=menu(lang,is_admin(uid))); return
            changed=con.execute(
                "UPDATE gift_cards SET uses_count=uses_count+1, status=CASE WHEN uses_count+1>=max_uses THEN 'redeemed' ELSE 'active' END, redeemed_by=?, redeemed_at=CURRENT_TIMESTAMP WHERE code=? AND status='active' AND uses_count<max_uses",
                (uid,code)
            )
            if changed.rowcount!=1:
                con.execute("DELETE FROM gift_redemptions WHERE code=? AND user_id=?",(code,uid))
                await update.message.reply_text(tr("invalid_gift",lang),reply_markup=menu(lang,is_admin(uid))); return
            con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?",(card["amount_usd"],uid))
        await update.message.reply_text(tr("gift_redeemed",lang,amount=money(card["amount_usd"])),reply_markup=menu(lang,is_admin(uid))); return
    if msg==labels["withdraw"]:
        context.user_data["withdraw_step"]="method"
        await update.message.reply_text(tr("choose_method",lang),reply_markup=ReplyKeyboardMarkup([[tr("usdt",lang),tr("bangladesh",lang)],[tr("back",lang)]],resize_keyboard=True)); return
    if context.user_data.get("withdraw_step")=="method":
        if msg not in (tr("usdt",lang),tr("bangladesh",lang)):
            await update.message.reply_text(tr("choose_method_error",lang),reply_markup=back_menu(lang)); return
        context.user_data["withdraw_method"]="USDT" if msg==tr("usdt",lang) else "BANGLADESH"
        context.user_data["withdraw_step"]="destination"
        await update.message.reply_text(tr("destination_prompt",lang),reply_markup=back_menu(lang)); return
    if context.user_data.get("withdraw_step")=="destination":
        context.user_data["withdraw_destination"]=msg[:300]
        context.user_data["withdraw_step"]="amount"
        await update.message.reply_text(tr("amount_prompt",lang),reply_markup=back_menu(lang)); return
    if context.user_data.get("withdraw_step")=="amount":
        try:
            amount=round(float(msg),2)
            if amount<=0: raise ValueError()
        except ValueError:
            await update.message.reply_text(tr("invalid_amount",lang),reply_markup=back_menu(lang)); return
        method=context.user_data["withdraw_method"]; dest=context.user_data["withdraw_destination"]
        context.user_data.clear()
        minimum=float(setting("minimum_withdrawal","1"))
        with db() as con:
            user=con.execute("SELECT balance_usd FROM users WHERE user_id=?",(uid,)).fetchone()
            if amount<minimum:
                await update.message.reply_text(tr("minimum_withdraw",lang,amount=money(minimum)),reply_markup=menu(lang,is_admin(uid))); return
            if not user or float(user["balance_usd"])<amount:
                await update.message.reply_text(tr("insufficient",lang),reply_markup=menu(lang,is_admin(uid))); return
            con.execute("UPDATE users SET balance_usd=balance_usd-? WHERE user_id=?",(amount,uid))
            cur=con.execute("INSERT INTO withdrawals(user_id,method,destination,amount_usd) VALUES(?,?,?,?)",(uid,method,dest,amount)); wid=cur.lastrowid
        await update.message.reply_text(tr("withdraw_submitted",lang,id=wid,amount=money(amount)),reply_markup=menu(lang,is_admin(uid)))
        await notify_admins(context,"admin_new_withdraw",id=wid,uid=uid,amount=money(amount),method=method,destination=dest); return
    if msg==labels["admin"]:
        if not is_admin(uid):
            await update.message.reply_text(tr("access_denied",lang),reply_markup=menu(lang,False)); return
        await update.message.reply_text(tr("admin_hint",lang),reply_markup=admin_menu(lang)); return
    mail_boxes = {
        "new_mail_box": ("NEW MAIL (under 5 hours)", "datetime(created_at) > datetime('now','-5 hours')"),
        "mail_5h": ("5 HOURS OLD", "datetime(created_at) <= datetime('now','-5 hours') AND datetime(created_at) > datetime('now','-1 day')"),
        "mail_1d": ("1 DAY OLD", "datetime(created_at) <= datetime('now','-1 day') AND datetime(created_at) > datetime('now','-4 days')"),
        "mail_4d": ("4 DAYS OLD", "datetime(created_at) <= datetime('now','-4 days')")
    }
    for box_key, (box_title, condition) in mail_boxes.items():
        if msg == labels[box_key] and is_admin(uid):
            with db() as con:
                rows=con.execute(
                    "SELECT id,user_id,profile_code,display_name,profile_type,birth_date,created_at FROM profiles "
                    "WHERE profile_type='NEW MAIL' AND status='pending' AND " + condition +
                    " ORDER BY datetime(created_at) DESC LIMIT 50"
                ).fetchall()
            body="\n\n".join([
                f"#{r['id']} | User {r['user_id']}\nCode: {r['profile_code']}\nCreated: {r['created_at']}"
                for r in rows
            ]) or f"No pending NEW MAIL in {box_title}."
            box_keyboard = (
                ReplyKeyboardMarkup([["🔎 SEARCH USER ID"], ["⬅️ BACK"]], resize_keyboard=True)
                if box_key == "new_mail_box" else admin_menu(lang)
            )
            await update.message.reply_text(f"{labels[box_key]}\n\n{body}",reply_markup=box_keyboard); return
    if msg==labels["demo_jobs"] and is_admin(uid):
        with db() as con:
            counts={r["status"]:r["n"] for r in con.execute("SELECT status,COUNT(*) n FROM demo_jobs GROUP BY status")}
            rows=con.execute("SELECT id,user_id,demo_email,status,created_at FROM demo_jobs ORDER BY id DESC LIMIT 20").fetchall()
        summary="\n".join(f"{name.title()}: {counts.get(name,0)}" for name in ("submitted","pending","processing","approved","rejected"))
        details="\n\n".join(f"#{r['id']} | User {r['user_id']} | {r['status'].upper()}\n{r['demo_email']}\n{r['created_at']}" for r in rows) or "No demo records yet."
        await update.message.reply_text("DEMO JOB TRACKER\n\n"+summary+"\n\n"+details,reply_markup=admin_menu(lang)); return
    if msg==labels["pending_tasks"] and is_admin(uid):
        with db() as con:
            rows=con.execute("SELECT id,user_id,details FROM tasks WHERE status='pending' ORDER BY id LIMIT 20").fetchall()
        body="\n\n".join([tr("admin_task_row",lang,id=r["id"],uid=r["user_id"],details=r["details"]) for r in rows]) or tr("no_pending_tasks",lang)
        await update.message.reply_text(body,reply_markup=admin_menu(lang)); return
    if msg==labels["withdrawals"] and is_admin(uid):
        with db() as con:
            rows=con.execute("SELECT id,user_id,method,destination,amount_usd FROM withdrawals WHERE status='pending' ORDER BY id LIMIT 20").fetchall()
        body="\n\n".join([tr("admin_withdraw_row",lang,id=r["id"],uid=r["user_id"],amount=money(r["amount_usd"]),method=r["method"],destination=r["destination"]) for r in rows]) or tr("no_pending_withdrawals",lang)
        await update.message.reply_text(body,reply_markup=admin_menu(lang)); return
    if msg==labels["members"] and is_admin(uid):
        with db() as con: total=con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        await update.message.reply_text(tr("registered_members",lang,count=total),reply_markup=admin_menu(lang)); return
    await update.message.reply_text(tr("menu_fallback",lang),reply_markup=menu(lang,is_admin(uid)))

async def demo_job(update, context):
    """Create an internal-only demo record; never creates or submits a real email account."""
    if not await admin_only(update): return
    if not context.args:
        await update.message.reply_text("Usage: /demo_job USER_ID [LABEL]")
        return
    try:
        target = int(context.args[0])
        if target <= 0: raise ValueError()
    except ValueError:
        await update.message.reply_text("USER_ID must be a positive Telegram ID.")
        return
    with db() as con:
        exists = con.execute("SELECT 1 FROM users WHERE user_id=?", (target,)).fetchone()
    if not exists:
        await update.message.reply_text("Member not found.")
        return
    label = " ".join(context.args[1:])[:60] or "Demo"
    slug = "".join(ch.lower() for ch in label if ch.isalnum())[:18] or "demo"
    # Use the reserved example.test domain so this can never be mistaken for a deliverable Gmail account.
    email = f"{slug}.{secrets.token_hex(4)}@example.test"
    demo_password = fake_demo_password()  # one-time fictional demo value; not stored
    with db() as con:
        cur = con.execute(
            "INSERT INTO demo_jobs(user_id,demo_email,status) VALUES(?,?, 'pending')",
            (target, email)
        )
        job_id = cur.lastrowid
    await update.message.reply_text(
        f"Demo record #{job_id} created for user {target}.\n"
        f"Demo credentials: {email} : {demo_password}\nStatus: PENDING\n"
        "INTERNAL DEMO ONLY — NOT SUBMITTED TO XGODO. This reserved example.test address is fictional."
    )
    try:
        await context.bot.send_message(chat_id=target, text=f"Your internal demo record #{job_id} was created.\n{email} : {demo_password}\nStatus: PENDING\nNot submitted to Xgodo; internal demo only.")
    except Exception:
        log.exception("Could not notify demo user %s", target)


async def demo_status(update, context):
    if not await admin_only(update): return
    valid = {"submitted", "pending", "processing", "approved", "rejected"}
    try:
        job_id = int(context.args[0])
        status = context.args[1].lower()
        if status not in valid: raise ValueError()
    except (IndexError, ValueError):
        await update.message.reply_text(
            "Usage: /demo_status JOB_ID submitted|pending|processing|approved|rejected"
        )
        return
    with db() as con:
        row = con.execute("SELECT user_id,demo_email,status FROM demo_jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            await update.message.reply_text("Demo job not found.")
            return
        con.execute(
            "UPDATE demo_jobs SET status=?,updated_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=?",
            (status, update.effective_user.id, job_id)
        )
    await update.message.reply_text(
        f"Demo job #{job_id}: {row['status'].upper()} → {status.upper()}.\n"
        "This status is recorded by an admin after checking the permitted test portal; "
        "the bot does not independently verify Xgodo."
    )
    try:
        await context.bot.send_message(
            chat_id=row["user_id"],
            text=f"Demo record #{job_id} status: {status.upper()}\n"
                 "Status recorded by the bot admin after manual review; not independently verified by the bot."
        )
    except Exception:
        log.exception("Could not notify demo user %s", row["user_id"])



def xgodo_fetch_task(task_id):
    """Read one task owned by the configured Xgodo account; never submits or changes tasks."""
    if not XGODO_API_KEY:
        raise RuntimeError("XGODO_API_KEY is not configured.")
    query = urllib.parse.urlencode({"task_id": task_id})
    request = urllib.request.Request(
        f"{XGODO_API_BASE}/tasks/details?{query}",
        data=b"{}",
        headers={
            "Authorization": f"Bearer {XGODO_API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "SM-Gmail-Farmer-Bot/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise RuntimeError("Xgodo API key is invalid or expired (401).") from None
        if exc.code == 404:
            raise RuntimeError("Task not found or not accessible to this Xgodo account (404).") from None
        raise RuntimeError(f"Xgodo API returned HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise RuntimeError("Could not reach Xgodo API or parse its response.") from None

    candidates = payload if isinstance(payload, list) else None
    if candidates is None and isinstance(payload, dict):
        for key in ("data", "tasks", "results"):
            if isinstance(payload.get(key), list):
                candidates = payload[key]
                break
        if candidates is None and any(k in payload for k in ("status", "job_task_id", "_id")):
            candidates = [payload]
    if not candidates:
        raise RuntimeError("Xgodo returned no accessible task record.")
    for task in candidates:
        if str(task.get("job_task_id") or task.get("_id") or task.get("task_id") or "") == task_id:
            return task
    raise RuntimeError("The requested task ID was not present in the API response.")


async def xgodo_link(update, context):
    if not await admin_only(update): return
    try:
        task_id, user_id = context.args[0], int(context.args[1])
        job_id = context.args[2] if len(context.args) > 2 else ""
        if not re.fullmatch(r"[a-fA-F0-9]{24}", task_id): raise ValueError()
        if user_id <= 0: raise ValueError()
        if job_id and not re.fullmatch(r"[a-fA-F0-9]{24}", job_id): raise ValueError()
    except (IndexError, ValueError):
        await update.message.reply_text("Usage: /xgodo_link TASK_ID TELEGRAM_USER_ID [JOB_ID]\nOnly link a genuine task belonging to your own Xgodo account.")
        return
    with db() as con:
        member = con.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone()
        if not member:
            await update.message.reply_text("Telegram member not found.")
            return
        con.execute(
            """INSERT INTO xgodo_task_links(task_id,user_id,job_id,linked_by)
               VALUES(?,?,?,?)
               ON CONFLICT(task_id) DO UPDATE SET user_id=excluded.user_id,
               job_id=excluded.job_id, linked_by=excluded.linked_by""",
            (task_id, user_id, job_id, update.effective_user.id),
        )
    await update.message.reply_text(f"Linked Xgodo task {task_id} to Telegram user {user_id}. No task was submitted or changed.")


async def xgodo_check(update, context):
    if not await admin_only(update): return
    if not XGODO_API_KEY:
        await update.message.reply_text("Xgodo status checker is not configured. Add XGODO_API_KEY in the host's private Environment/Secrets settings; never send it in Telegram.")
        return
    if context.args:
        task_ids = [context.args[0]]
        if not re.fullmatch(r"[a-fA-F0-9]{24}", task_ids[0]):
            await update.message.reply_text("Usage: /xgodo_check [TASK_ID]")
            return
    else:
        with db() as con:
            task_ids = [r["task_id"] for r in con.execute(
                "SELECT task_id FROM xgodo_task_links ORDER BY linked_at DESC LIMIT 20"
            )]
        if not task_ids:
            await update.message.reply_text("No Xgodo tasks are linked yet. Use /xgodo_link TASK_ID TELEGRAM_USER_ID [JOB_ID].")
            return

    reports = []
    for task_id in task_ids[:10]:
        try:
            task = await asyncio.to_thread(xgodo_fetch_task, task_id)
            status = str(task.get("status", "unknown")).lower()
            changed_user = None
            with db() as con:
                previous = con.execute(
                    "SELECT user_id,last_status FROM xgodo_task_links WHERE task_id=?", (task_id,)
                ).fetchone()
                if previous:
                    changed_user = previous["user_id"] if previous["last_status"] != status else None
                    con.execute(
                        "UPDATE xgodo_task_links SET last_status=?,last_updated=CURRENT_TIMESTAMP WHERE task_id=?",
                        (status, task_id),
                    )
            title = str(task.get("job_title") or "Xgodo task")[:100]
            updated = str(task.get("updated") or task.get("added") or "time unavailable")[:40]
            reports.append(f"{task_id}\n{title}\nStatus: {status.upper()}\nUpdated: {updated}")
            if changed_user:
                try:
                    await context.bot.send_message(
                        chat_id=changed_user,
                        text=f"Xgodo task status changed.\nTask: {task_id}\nStatus: {status.upper()}\nThis status was read from Xgodo's API."
                    )
                except Exception:
                    log.exception("Could not notify Telegram user %s about Xgodo task", changed_user)
        except RuntimeError as exc:
            reports.append(f"{task_id}\nCheck failed: {exc}")
    await update.message.reply_text("XGODO READ-ONLY STATUS CHECK\n\n" + "\n\n".join(reports))


async def demo_jobs(update, context):
    if not await admin_only(update): return
    with db() as con:
        counts = {
            row["status"]: row["n"]
            for row in con.execute("SELECT status,COUNT(*) n FROM demo_jobs GROUP BY status")
        }
        rows = con.execute(
            "SELECT id,user_id,demo_email,status,created_at FROM demo_jobs ORDER BY id DESC LIMIT 20"
        ).fetchall()
    summary = "\n".join(
        f"{name.title()}: {counts.get(name, 0)}"
        for name in ("submitted", "pending", "processing", "approved", "rejected")
    )
    details = "\n\n".join(
        f"#{r['id']} | User {r['user_id']} | {r['status'].upper()}\n{r['demo_email']}\n{r['created_at']}"
        for r in rows
    ) or "No demo records yet."
    await update.message.reply_text("DEMO JOB TRACKER\n\n" + summary + "\n\n" + details)


async def my_demo_jobs(update, context):
    """Let a member view only their own fictional internal demo records."""
    remember_user(update)
    uid = update.effective_user.id
    with db() as con:
        rows = con.execute(
            "SELECT id,demo_email,status,created_at,updated_at FROM demo_jobs "
            "WHERE user_id=? ORDER BY id DESC LIMIT 20",
            (uid,)
        ).fetchall()
    if not rows:
        await update.message.reply_text(
            "You have no internal demo records yet.\n"
            "These records are fictional test data only and are never submitted to Xgodo."
        )
        return
    details = "\\n\\n".join(
        f"Demo #{r['id']} | {r['status'].upper()}\\n"
        f"{r['demo_email']}\\nCreated: {r['created_at']}\\nUpdated: {r['updated_at']}"
        for r in rows
    )
    await update.message.reply_text(
        "YOUR INTERNAL DEMO RECORDS\\n\\n" + details +
        "\\n\\nFictional test records only — not real Gmail accounts and not submitted to Xgodo."
    )


async def admin_only(update):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text(tr("access_denied",get_language(update.effective_user.id)))
        return False
    return True

async def setrate(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try:
        rate=float(context.args[0])
        if rate<=0: raise ValueError()
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_setrate",lang)); return
    set_setting("usd_rate",rate)
    set_setting("fx_BDT",rate)
    await update.message.reply_text(tr("rate_updated",lang,symbol="৳",rate=f"{rate:g}"))

async def setminimum(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try:
        amount=float(context.args[0])
        if amount<=0: raise ValueError()
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_setminimum",lang)); return
    set_setting("minimum_withdrawal",amount)
    await update.message.reply_text(tr("minimum_updated",lang,amount=money(amount)))

async def giftcard(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try:
        amount=round(float(context.args[0]),2)
        if amount<=0: raise ValueError()
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_giftcard",lang)); return
    code="SMGC-"+"".join(secrets.choice(string.ascii_uppercase+string.digits) for _ in range(12))
    with db() as con: con.execute("INSERT INTO gift_cards(code,amount_usd) VALUES(?,?)",(code,amount))
    await update.message.reply_text(tr("giftcard_created",lang,code=code,amount=money(amount)))

async def credit(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try:
        target,amount=int(context.args[0]),round(float(context.args[1]),2)
        if amount<=0: raise ValueError()
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_credit",lang)); return
    with db() as con:
        exists=con.execute("SELECT 1 FROM users WHERE user_id=?",(target,)).fetchone()
        if not exists:
            await update.message.reply_text(tr("user_not_found",lang)); return
        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?",(amount,target))
    await update.message.reply_text(tr("credited",lang,amount=money(amount),uid=target))

async def approve_profile(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try: pid=int(context.args[0])
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_approve_profile",lang)); return
    with db() as con:
        cur=con.execute("UPDATE profiles SET status='approved',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",(update.effective_user.id,pid))
    await update.message.reply_text(tr("profile_approved_admin",lang) if cur.rowcount else tr("pending_profile_missing",lang))
    if cur.rowcount:
        with db() as con: row=con.execute("SELECT user_id FROM profiles WHERE id=?",(pid,)).fetchone()
        await notify_user(context,row["user_id"],"approved_profile",id=pid)

async def reject_profile(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try: pid=int(context.args[0])
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_reject_profile",lang)); return
    with db() as con:
        cur=con.execute("UPDATE profiles SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",(update.effective_user.id,pid))
    await update.message.reply_text(tr("profile_rejected_admin",lang) if cur.rowcount else tr("pending_profile_missing",lang))
    if cur.rowcount:
        with db() as con: row=con.execute("SELECT user_id FROM profiles WHERE id=?",(pid,)).fetchone()
        await notify_user(context,row["user_id"],"rejected_profile",id=pid)

async def approve_task(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try:
        tid,reward=int(context.args[0]),round(float(context.args[1]),2)
        if reward<0: raise ValueError()
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_approve_task",lang)); return
    with db() as con:
        row=con.execute("SELECT user_id FROM tasks WHERE id=? AND status='pending'",(tid,)).fetchone()
        if not row:
            await update.message.reply_text(tr("pending_task_missing",lang)); return
        changed=con.execute("UPDATE tasks SET status='approved',reward_usd=?,reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",(reward,update.effective_user.id,tid))
        if changed.rowcount!=1:
            await update.message.reply_text(tr("task_already_reviewed",lang)); return
        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?",(reward,row["user_id"]))
    await update.message.reply_text(tr("task_approved_admin",lang,amount=money(reward)))
    await notify_user(context,row["user_id"],"approved_task",id=tid,amount=money(reward))

async def reject_task(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try: tid=int(context.args[0])
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_reject_task",lang)); return
    with db() as con:
        cur=con.execute("UPDATE tasks SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",(update.effective_user.id,tid))
    await update.message.reply_text(tr("task_rejected_admin",lang) if cur.rowcount else tr("pending_task_missing",lang))
    if cur.rowcount:
        with db() as con: row=con.execute("SELECT user_id FROM tasks WHERE id=?",(tid,)).fetchone()
        await notify_user(context,row["user_id"],"rejected_task",id=tid)

async def approve_withdraw(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try: wid=int(context.args[0])
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_approve_withdraw",lang)); return
    with db() as con:
        cur=con.execute("UPDATE withdrawals SET status='approved',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",(update.effective_user.id,wid))
    await update.message.reply_text(tr("withdraw_approved_admin",lang) if cur.rowcount else tr("pending_withdraw_missing",lang))
    if cur.rowcount:
        with db() as con: row=con.execute("SELECT user_id,amount_usd FROM withdrawals WHERE id=?",(wid,)).fetchone()
        await notify_user(context,row["user_id"],"approved_withdraw",id=wid,amount=money(row["amount_usd"]))

async def reject_withdraw(update,context):
    if not await admin_only(update): return
    lang=get_language(update.effective_user.id) or "en"
    try: wid=int(context.args[0])
    except (IndexError,ValueError):
        await update.message.reply_text(tr("usage_reject_withdraw",lang)); return
    with db() as con:
        row=con.execute("SELECT user_id,amount_usd FROM withdrawals WHERE id=? AND status='pending'",(wid,)).fetchone()
        if not row:
            await update.message.reply_text(tr("pending_withdraw_missing",lang)); return
        changed=con.execute("UPDATE withdrawals SET status='rejected',reviewed_at=CURRENT_TIMESTAMP,reviewed_by=? WHERE id=? AND status='pending'",(update.effective_user.id,wid))
        if changed.rowcount!=1:
            await update.message.reply_text(tr("withdraw_already_reviewed",lang)); return
        con.execute("UPDATE users SET balance_usd=balance_usd+? WHERE user_id=?",(row["amount_usd"],row["user_id"]))
    await update.message.reply_text(tr("withdraw_rejected_admin",lang))
    await notify_user(context,row["user_id"],"rejected_task",id=wid)

async def balance_cmd(update,context):
    remember_user(update)
    uid = update.effective_user.id
    lang = get_language(uid) or "en"
    with db() as con:
        verified = con.execute("SELECT channel_verified FROM users WHERE user_id=?", (uid,)).fetchone()
    if not verified or not verified["channel_verified"]:
        if not get_language(uid):
            await update.message.reply_text(tr("choose_language","en"),reply_markup=language_keyboard())
        else:
            await update.message.reply_text(join_prompt(lang),reply_markup=join_keyboard(lang))
        return
    await show_wallet(update,uid)

def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN is missing. Set it in the environment or .env file.")
    init_db()
    app=Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CallbackQueryHandler(verify_channel_callback, pattern="^verify_channel$"))
    app.add_handler(CallbackQueryHandler(message_editor_callback, pattern=r"^msg_edit:"))
    app.add_handler(CommandHandler("help",help_cmd))
    app.add_handler(CommandHandler("language",language_cmd))
    app.add_handler(CommandHandler("balance",balance_cmd))
    app.add_handler(CommandHandler("setrate",setrate))
    app.add_handler(CommandHandler("setminimum",setminimum))
    app.add_handler(CommandHandler("giftcard",giftcard))
    app.add_handler(CommandHandler("credit",credit))
    app.add_handler(CommandHandler("demo_job",demo_job))
    app.add_handler(CommandHandler("demo_status",demo_status))
    app.add_handler(CommandHandler("demo_jobs",demo_jobs))
    app.add_handler(CommandHandler("my_demo_jobs",my_demo_jobs))
    app.add_handler(CommandHandler("xgodo_link",xgodo_link))
    app.add_handler(CommandHandler("xgodo_check",xgodo_check))
    app.add_handler(CommandHandler("approve_profile",approve_profile))
    app.add_handler(CommandHandler("reject_profile",reject_profile))
    app.add_handler(CommandHandler("approve_task",approve_task))
    app.add_handler(CommandHandler("reject_task",reject_task))
    app.add_handler(CommandHandler("approve_withdraw",approve_withdraw))
    app.add_handler(CommandHandler("reject_withdraw",reject_withdraw))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,handle))
    log.info("SM GMAIL FARMER BOT polling started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__=="__main__":
    main()
