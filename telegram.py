import logging
import os
import sqlite3
import threading
from contextlib import closing
from urllib.parse import urlsplit

import feedparser
import requests
import schedule
import telebot
from bs4 import BeautifulSoup
from telebot import types
from telebot.apihelper import ApiException

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise SystemExit("Set TELEGRAM_BOT_TOKEN before running the bot.")

try:
    ADMIN_ID = int(os.getenv("TELEGRAM_ADMIN_ID") or "0")
except ValueError:
    raise SystemExit("TELEGRAM_ADMIN_ID must be a Telegram numeric user ID.")

DATABASE = os.getenv("TELEGRAM_BOT_DB", "bot_users.db")
bot = telebot.TeleBot(TOKEN)
logger = logging.getLogger(__name__)


def is_admin(message):
    return message.chat.type == "private" and message.from_user.id == ADMIN_ID


def init_db():
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY)")
        columns = {column[1] for column in conn.execute("PRAGMA table_info(users)")}
        for column in ("username", "first_name"):
            if column in columns:
                conn.execute(f"ALTER TABLE users DROP COLUMN {column}")


def subscriber_ids():
    with closing(sqlite3.connect(DATABASE)) as conn:
        return [row[0] for row in conn.execute("SELECT user_id FROM users")]


def save_user(user):
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user.id,))


#Weather
def get_weather(city):
    api_key = os.getenv("OPENWEATHER_API_KEY")
    if not api_key:
        return "Прогноз погоды пока не настроен."
    if not city:
        return "Введите название города текстом."
    try:
        response = requests.get(
            "https://api.openweathermap.org/data/2.5/weather",
            params={"q": city, "appid": api_key, "units": "metric", "lang": "ru"},
            timeout=10,
        )
        if response.status_code == 404:
            return "Город не найден."
        response.raise_for_status()
        data = response.json()
        return (
            f"Погода в {data['name']}:\n"
            f"🌡 Температура: {data['main']['temp']}°C\n"
            f"💧 Влажность: {data['main']['humidity']}%\n"
            f"🌬 Ветер: {data['wind']['speed']} м/с\n"
            f"{data['weather'][0]['description'].capitalize()}"
        )
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return "Не удалось получить прогноз. Попробуйте позже."


# ---------- Создаем кнопки ----------
def main_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    btn0=types.KeyboardButton("/weather")
    btn1 = types.KeyboardButton("/news")
    btn2 = types.KeyboardButton("/help")
    btn3 = types.KeyboardButton("/site")
    btn4 = types.KeyboardButton("Мой ID")
    btn5=types.KeyboardButton("/donate")
    markup.add(btn0,btn1, btn2)
    markup.add(btn3, btn4,btn5)
    return markup


NEWS_UNAVAILABLE = "Не удалось получить новости. Попробуйте позже."
NEWS_EMPTY = "Новости не найдены."


def get_habr_news():
    try:
        response = requests.get("https://habr.com/ru/rss/news/", params={"fl": "ru"}, timeout=10)
        response.raise_for_status()
        feed = feedparser.parse(response.content)
    except requests.RequestException:
        return None, NEWS_UNAVAILABLE

    if not feed.entries:
        return None, NEWS_EMPTY

    news = feed.entries[0]
    title = news.get("title", "Новости Хабра")
    link = news.get("link", "")
    summary = BeautifulSoup(news.get("summary", ""), "html.parser")
    article = summary
    if allowed_habr_url(link, {"habr.com"}):
        try:
            response = requests.get(link, timeout=10, allow_redirects=False)
            if response.ok and not response.is_redirect:
                page = BeautifulSoup(response.content, "html.parser")
                article = page.select_one(".article-formatted-body") or summary
        except requests.RequestException:
            pass
    else:
        link = "https://habr.com/ru/news/"

    body = article.get_text("\n", strip=True)
    image = article.find("img") or summary.find("img")
    photo = image.get("src", "") if image else ""
    if not allowed_habr_url(photo, {"habr.com", "habrastorage.org"}):
        photo = None

    heading = f"{title[:300]}\n\n"
    footer = f"\n\n{link[:400]}"
    limit = 4096 - len(heading) - len(footer)
    return photo, heading + body[:limit] + footer


def allowed_habr_url(url, domains):
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return (
            parts.scheme == "https"
            and not parts.username
            and not parts.password
            and any(host == domain or host.endswith("." + domain) for domain in domains)
        )
    except (TypeError, ValueError):
        return False


def send_news(chat_id, photo, text):
    if photo:
        try:
            bot.send_photo(chat_id, photo=photo, caption=text if len(text) <= 1024 else None)
        except (ApiException, requests.RequestException):
            pass
        else:
            if len(text) <= 1024:
                return
    bot.send_message(chat_id, text)


@bot.message_handler(commands=['start'])
def start(message):
    if message.chat.type == "private":
        save_user(message.from_user)
    bot.send_message(
        message.chat.id,
        f"Привет, {message.from_user.first_name}! Я бот IT-новостей. Команды: /help",
        reply_markup=main_menu(),
    )


@bot.message_handler(commands=['donate'])
def donate(message):
    link = os.getenv("DONATION_URL", "")
    text = f"Спасибо за поддержку!\n{link}" if link.startswith("https://") else "Спасибо за интерес!"
    bot.send_message(message.chat.id, text)


#the weather command
@bot.message_handler(commands=['weather'])
def weather(message):
    # сұраймыз қаланы
    msg = bot.send_message(message.chat.id, "Введите город для прогноза погоды:")
    bot.register_next_step_handler(msg, show_weather)

def show_weather(message):
    city = (message.text or "").strip()
    result = get_weather(city)
    bot.send_message(message.chat.id, result)



# ---------------- /help ----------------
@bot.message_handler(commands=['help'])
def help(message):
    text = (
        "/donate — поддержать автора 💳\n"
        "/stop — отключить рассылку\n"
        "/site — открыть сайт\n"
        "/about — о боте\n"
        "/news — IT новости\n"
        "/weather - Посмотреть прогноз погоды\n"
        "привет / hi — поздороваться\n"
        "id — твой ID\n"
    )

    if is_admin(message):
        text += "\n🔐 Админ: /admin"

    bot.send_message(message.chat.id, text, reply_markup=main_menu())


# ---------------- /about ----------------
@bot.message_handler(commands=['about'])
def about(message):
    bot.send_message(message.chat.id, "Этот бот сделан для любителей IT!")


# ---------------- /news ----------------
@bot.message_handler(commands=['news'])
def news(message):
    photo, text = get_habr_news()
    send_news(message.chat.id, photo, text)


# ---------------- /site ----------------
@bot.message_handler(commands=['site'])
def site(message):
    bot.send_message(message.chat.id, os.getenv("BOT_SITE_URL", "https://habr.com/ru/news/"))


# ---------------- ADMIN PANEL ----------------
@bot.message_handler(commands=['admin'])
def admin(message):
    if not is_admin(message):
        return bot.send_message(message.chat.id, "❌ Нет доступа")

    bot.send_message(
        message.chat.id,
        "🔐 Админ панель:\n"
        "/stats — статистика\n"
        "/users — список пользователей\n"
        "/broadcast — рассылка"
    )


# ---------------- /stats ----------------
@bot.message_handler(commands=['stats'])
def stats(message):
    if is_admin(message):
        bot.send_message(message.chat.id, f"👥 Пользователей в базе: {len(subscriber_ids())}")


# ---------------- /users ----------------
@bot.message_handler(commands=['users'])
def users(message):
    if not is_admin(message):
        return
    ids = subscriber_ids()
    if not ids:
        bot.send_message(message.chat.id, "Пользователей нет.")
    for offset in range(0, len(ids), 100):
        page = "\n".join(str(user_id) for user_id in ids[offset:offset + 100])
        bot.send_message(message.chat.id, f"Пользователи:\n{page}")


# ---------------- BROADCAST ----------------
@bot.message_handler(commands=['broadcast'])
def broadcast(message):
    if not is_admin(message):
        return

    ask = bot.send_message(message.chat.id, "Введите текст рассылки:")
    bot.register_next_step_handler(ask, send_all)


def send_all(message):
    if not is_admin(message) or not message.text:
        return
    sent = deliver(message.text)
    bot.send_message(message.chat.id, f"📨 Отправлено: {sent} пользователям")


def deliver(text, photo=None):
    sent = 0
    for user_id in subscriber_ids():
        try:
            send_news(user_id, photo, text)
            sent += 1
        except (ApiException, requests.RequestException):
            logger.warning("Could not deliver a Telegram message.")
    return sent


# ---------------- ЧАТ + кнопки ----------------
@bot.message_handler(func=lambda message: message.text and not message.text.startswith("/"))
def chat(message):
    msg = message.text.lower()

    if msg == "помощь":
        return bot.send_message(message.chat.id, "Команды: /help")

    if msg == "сайт":
        return site(message)

    if msg == "мой id":
        return bot.send_message(message.chat.id, f"ID: {message.from_user.id}")

    if msg == "привет":
        return bot.send_message(message.chat.id, f"Привет, {message.from_user.first_name}!")

    if msg == "hi":
        return bot.send_message(message.chat.id, f"Hi, {message.from_user.first_name}!")

    bot.send_message(message.chat.id, "Не понял 🙃. Напиши /help")


def auto_news():
    photo, text = get_habr_news()
    if text not in (NEWS_EMPTY, NEWS_UNAVAILABLE):
        deliver(text, photo)


def scheduler(stop):
    schedule.every(1).hours.do(auto_news)
    while not stop.wait(1):
        schedule.run_pending()


@bot.message_handler(commands=["stop"])
def unsubscribe(message):
    if message.chat.type != "private":
        return
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("DELETE FROM users WHERE user_id = ?", (message.from_user.id,))
    bot.send_message(message.chat.id, "Рассылка отключена. Чтобы подписаться снова, нажмите /start.")


def main():
    init_db()
    stop = threading.Event()
    worker = threading.Thread(target=scheduler, args=(stop,), daemon=True)
    worker.start()
    try:
        bot.infinity_polling()
    finally:
        stop.set()


if __name__ == "__main__":
    main()
